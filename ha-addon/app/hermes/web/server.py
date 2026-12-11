"""One router for the ingress panel (8099) and the token-protected public panel (8100).

Both surfaces render the same pages and run the same actions; only the base
address differs: relative ("." / "..") behind ingress, `/public/<token>` publicly.
"""

import gzip
import hashlib
import hmac
import json
import math
import re
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Dict, List, Optional, Protocol, Tuple

from ..config import read_options
from ..constants import APP_VERSION, PROCESS_BOOT_ID
from ..logging_utils import log, redact
from ..notifier import Pushover
from .. import siteicons
from ..providers.registry import PROVIDER_TYPES, ProviderSet
from ..utils import local_now, parse_bool
from . import assets
from .access import Session, WebAccess
from .dashboard import clear_dashboard_cache, dashboard_live_html, render_dashboard_page
from .icons import HERMES_ICON_PNG, HERMES_ICON_SVG, render_web_manifest
from .pages import link
from .pin import csrf_field, render_configure_page, render_lock_button, render_pin_change_link, render_pin_page
from .statistics import clear_statistics_cache, render_statistics_page, statistics_live_html
from .settings import (
    export_cards_payload,
    handle_cards_import,
    handle_restart,
    handle_settings_save,
    link_check_result,
    render_restart_page,
    render_settings_page,
    start_link_check,
)

PUBLIC_TOKEN_MIN_LENGTH = 24
# Text responses above this size are gzip-compressed when the browser accepts it.
GZIP_MIN_BYTES = 1024
HTML = "text/html; charset=utf-8"
TEXT = "text/plain; charset=utf-8"


class Runtime(Protocol):
    """What the panel needs from the running Hermes application."""

    config_error: str

    def health(self) -> Tuple[bool, str]: ...

    def reset_notifications(self) -> Tuple[bool, str]: ...

    def reset_price_history(self) -> Tuple[bool, str]: ...

    def reset_statistics(self) -> Tuple[bool, str]: ...

    def check_card_now(self, tracking_id: str) -> Tuple[bool, str]: ...


@dataclass
class Request:
    method: str
    path: str  # below the surface base, e.g. "/settings"
    base: str
    params: Dict[str, List[str]]
    body: bytes = b""
    cookie: str = ""
    cookie_path: str = "/"
    trusted_ingress: bool = False
    secure: bool = False

    @property
    def lock_scope(self) -> str:
        """Failed PINs are counted per surface so a public attacker never locks Home Assistant users out."""
        return "ingress" if self.trusted_ingress else "public"

    @property
    def scope(self) -> str:
        return self.base if self.base.startswith("/public/") else self.cookie_path


@dataclass
class Response:
    status: int
    payload: bytes = b""
    content_type: str = TEXT
    headers: Dict[str, str] = field(default_factory=dict)


NOT_FOUND = Response(404, b"not found\n")


PUBLIC_OPTIONS_TTL_SECONDS = 5.0
_public_options: Dict[str, object] = {"at": -math.inf, "enabled": False, "token": ""}
_public_options_lock = threading.Lock()


def refresh_public_options() -> None:
    """Forget the cached public-panel options; called after settings are saved."""
    with _public_options_lock:
        _public_options["at"] = -math.inf


def public_token_allowed(token: str) -> bool:
    # Every public request asks this, so the options file is re-read at most every few seconds.
    with _public_options_lock:
        if time.monotonic() - float(_public_options["at"]) > PUBLIC_OPTIONS_TTL_SECONDS:
            options = read_options()
            _public_options.update(at=time.monotonic(),
                                   enabled=parse_bool(options.get("public_dashboard_enabled"), default=False),
                                   token=str(options.get("public_dashboard_token") or "").strip())
        enabled, expected = bool(_public_options["enabled"]), str(_public_options["token"])
    return enabled and len(expected) >= PUBLIC_TOKEN_MIN_LENGTH and hmac.compare_digest(token.encode(), expected.encode())


def split_request(raw_path: str, method: str, body: bytes, public_only: bool) -> Optional[Request]:
    """Find the surface of a request; None when it must be answered with 404."""
    parsed = urllib.parse.urlparse(raw_path)
    params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    parts = [urllib.parse.unquote(part) for part in parsed.path.split("/") if part]
    if parts and parts[0] == "public":
        if len(parts) < 2 or not public_token_allowed(parts[1]):
            return None
        base = f"/public/{urllib.parse.quote(parts[1], safe='')}"
        return Request(method, "/" + "/".join(parts[2:]), base, params, body)
    if public_only:
        return Request(method, "/health", ".", params, body) if parts == ["health"] else None
    depth = len(parts) if parsed.path.endswith("/") and parts else max(len(parts) - 1, 0)
    base = "/".join([".."] * depth) if depth else "."
    return Request(method, "/" + "/".join(parts), base, params, body)


def redirect(request: Request, target: str, **query: str) -> Response:
    location = link(request.base, target)
    if query:
        location += "?" + urllib.parse.urlencode(query)
    return Response(303, headers={"Location": location})


def send_test_notification() -> Tuple[bool, str]:
    options = read_options()
    notifier = Pushover(options.get("pushover_user_key", ""), options.get("pushover_api_token", ""))
    try:
        if not notifier.configured:
            return False, "Pushover anahtarları eksik. Home Assistant'ta Hermes yapılandırmasını kontrol et."
        notifier.send("Hermes test", "Hermes test bildirimi. Ayarlar sağlıklı görünüyor.")
        return True, "Pushover test bildirimi gönderildi."
    except Exception as exc:  # noqa: BLE001
        status = getattr(getattr(exc, "response", None), "status_code", None)
        detail = f"HTTP {status}" if status else type(exc).__name__
        return False, f"Pushover test bildirimi gönderilemedi: {redact(detail)}. Anahtarları ve bağlantıyı kontrol et."
    finally:
        notifier.close()


def _site_icon(site: str) -> "Response":
    data = siteicons.icon_png(site)
    return Response(200, data, "image/png") if data else Response(404, b"", TEXT)


ASSETS: Dict[str, Callable[[Request], Response]] = {
    "/app.css": lambda _r: Response(200, assets.APP_CSS.encode("utf-8"), "text/css; charset=utf-8"),
    "/settings.js": lambda _r: Response(200, assets.SETTINGS_SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8"),
    "/pin.js": lambda _r: Response(200, assets.PIN_SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8"),
    "/session.js": lambda _r: Response(200, assets.SESSION_SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8"),
    "/restart.js": lambda _r: Response(200, assets.RESTART_SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8"),
    "/live.js": lambda _r: Response(200, assets.LIVE_SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8"),
    "/confirm.js": lambda _r: Response(200, assets.CONFIRM_SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8"),
    "/overview.js": lambda _r: Response(200, assets.OVERVIEW_SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8"),
    **{f"/fonts/{name}": (lambda _r, name=name: Response(200, assets.read_font(name), "font/woff2")) for name in assets.FONT_FILES},
    "/icon.png": lambda _r: Response(200, HERMES_ICON_PNG, "image/png"),
    "/icon.svg": lambda _r: Response(200, HERMES_ICON_SVG, "image/svg+xml"),
    "/manifest.webmanifest": lambda r: Response(200, render_web_manifest(r.base), "application/manifest+json; charset=utf-8"),
    **{f"/site-icon/{provider.site}.png": (lambda _r, site=provider.site: _site_icon(site)) for provider in PROVIDER_TYPES},
}


LIVE_PARTS = {
    "/live/dashboard": lambda base, _params: dashboard_live_html(base),
    "/live/statistics": statistics_live_html,
}


class Router:
    def __init__(self, runtime: Runtime, access: Optional[WebAccess] = None) -> None:
        self.runtime = runtime
        self.access = access or WebAccess()
        self._spare_providers = None

    def _cookie(self, request: Request, token: str) -> str:
        return self.access.cookie(token, request.scope, request.secure)

    def _pin_reply(self, request: Request, *, status: int = 200, error: str = "", configure: bool = False) -> Response:
        session = self.access.session(request.cookie, request.scope)
        headers = {}
        if not session:
            try:
                token, session = self.access.create_session(request.scope)
            except RuntimeError:
                return Response(503, "Sunucu şu an meşgul, biraz sonra tekrar dene.\n".encode("utf-8"))
            headers["Set-Cookie"] = self._cookie(request, token)
        if configure:
            payload = render_configure_page(request.base, session.csrf, configured=self.access.configured, error=error)
        else:
            payload = render_pin_page(request.base, session.csrf, configured=self.access.configured,
                                      trusted=request.trusted_ingress, error=error,
                                      expired=request.params.get("expired") == ["1"], retry_after=self.access.retry_after(request.lock_scope))
        return Response(status, payload, HTML, headers)

    def _decorate(self, request: Request, response: Response, session: Session) -> Response:
        if response.content_type != HTML or not response.payload:
            return response
        html = response.payload.decode("utf-8")
        # All POST forms share one authorization/CSRF boundary, including legacy actions.
        html = re.sub(r"(<form\b[^>]*\bmethod=['\"]post['\"][^>]*>)",
                      lambda match: match[0] + csrf_field(session.csrf), html, flags=re.IGNORECASE)
        remaining = max(0, math.floor(session.deadline - self.access.clock()))
        script = (f"<script id='hermes-session-script' src='{escape(link(request.base, 'session.js'), quote=True)}?v={APP_VERSION}' "
                  f"data-csrf='{escape(session.csrf, quote=True)}' data-remaining='{remaining}' "
                  f"data-touch-path='{escape(link(request.base, 'auth/touch'), quote=True)}' "
                  f"data-status-path='{escape(link(request.base, 'auth/status'), quote=True)}' "
                  f"data-pin-path='{escape(link(request.base, 'auth/pin'), quote=True)}?expired=1' defer></script>")
        before, sep, after = html.rpartition("</body>")
        response.payload = (before + script + sep + after if sep else html + script).encode("utf-8")
        return response

    @staticmethod
    def _form(request: Request) -> Dict[str, List[str]]:
        return urllib.parse.parse_qs(request.body.decode("utf-8", errors="replace"), keep_blank_values=True, max_num_fields=5000)

    def _auth_action(self, request: Request, path: str, session: Optional[Session]) -> Response:
        if path == "/auth/configure" and not request.trusted_ingress:
            return NOT_FOUND
        form = self._form(request)
        if not self.access.valid_csrf(session, form.get("csrf_token", [""])[0]):
            return Response(403, "Oturum geçersiz. Sayfayı yenile ve tekrar dene.\n".encode("utf-8"))
        if path == "/auth/configure":
            pin = form.get("pin", [""])[0]
            if pin != form.get("pin_confirm", [""])[0] or not self.access.configure(pin):
                return self._pin_reply(request, status=400, configure=True, error="Aynı 4 haneli PIN’i iki alana da gir.")
            # Saving a PIN does not bypass PIN entry, and invalidates other browsers.
            response = redirect(request, "auth/pin")
            response.headers["Set-Cookie"] = self._cookie(request, "")
            return response
        if path == "/auth/unlock":
            if not self.access.verify(form.get("pin", [""])[0], request.lock_scope):
                self.access.discard(request.cookie)
                return self._pin_reply(request, status=429 if self.access.retry_after(request.lock_scope) else 401,
                                       error="PIN yanlış. Tekrar dene." if self.access.configured else "PIN kullanıma hazır değil.")
            self.access.discard(request.cookie)
            token, _ = self.access.create_session(request.scope, authenticated=True)
            response = redirect(request, "settings")
            response.headers["Set-Cookie"] = self._cookie(request, token)
            return response
        if not session or not session.authenticated:
            return Response(401, b"PIN required\n")
        if path == "/auth/lock":
            self.access.discard(request.cookie)
            response = redirect(request, "auth/pin")
            response.headers["Set-Cookie"] = self._cookie(request, "")
            return response
        if path == "/auth/touch":
            self.access.session(request.cookie, request.scope, touch=True)
            return self._session_status(session)
        return NOT_FOUND

    def _session_status(self, session: Session) -> Response:
        return Response(200, json.dumps({"remaining": max(0, math.floor(session.deadline - self.access.clock()))}).encode(),
                        "application/json; charset=utf-8")

    def handle(self, request: Request) -> Response:
        path = request.path.rstrip("/") or "/"
        # An explicit guest allowlist keeps future management routes protected by default.
        if request.method == "GET" and path in {"/", "/live/dashboard", "/health", "/restarting", "/settings/restarting", *ASSETS}:
            return self._get(request, path)
        if path == "/internal/runtime":
            # HA-authenticated maintenance only; never accessible on the public surface.
            if request.method == "GET" and request.trusted_ingress:
                return self._get(request, "/runtime")
            return NOT_FOUND
        session = self.access.session(request.cookie, request.scope)
        if request.method == "GET" and path in {"/auth/pin", "/auth/configure"}:
            if path == "/auth/configure" and not request.trusted_ingress:
                return NOT_FOUND
            return self._pin_reply(request, configure=path == "/auth/configure")
        if request.method == "POST" and path in {"/auth/unlock", "/auth/configure", "/auth/lock", "/auth/touch"}:
            return self._auth_action(request, path, session)
        if not session or not session.authenticated:
            if request.method == "GET" and path in {"/settings", "/statistics"}:
                return self._pin_reply(request)
            return Response(401, b"PIN required\n")
        if request.method == "GET" and path == "/auth/status":
            return self._session_status(session)  # background polling never extends the session
        if request.method == "POST":
            form = self._form(request)
            if not self.access.valid_csrf(session, form.get("csrf_token", [""])[0]):
                return Response(403, b"invalid form token\n")
            if not (path == "/settings/check" and "job" in form):
                self.access.session(request.cookie, request.scope, touch=True)
            return self._post(request, path)
        if request.method == "GET":
            if path not in LIVE_PARTS and path != "/runtime":
                self.access.session(request.cookie, request.scope, touch=True)
            return self._decorate(request, self._get(request, path), session)
        return Response(405, b"method not allowed\n")

    def _get(self, request: Request, path: str) -> Response:
        if path == "/health":
            ok, detail = self.runtime.health()
            body_text = "ok" if ok else ("unhealthy" if request.base.startswith("/public/") else detail)
            return Response(200 if ok else 503, f"{body_text}\n".encode("utf-8"),
                            headers={"X-Hermes-Boot": PROCESS_BOOT_ID})
        if path == "/runtime":
            return Response(200, json.dumps(self.runtime.metrics(), ensure_ascii=False).encode("utf-8"),
                            "application/json; charset=utf-8")
        if path == "/settings/export-cards":
            payload = json.dumps(export_cards_payload(), ensure_ascii=False, indent=2).encode("utf-8")
            filename = f"hermes-kartlar-{local_now().strftime('%Y%m%d')}.json"
            return Response(
                200,
                payload,
                "application/json; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        if path in LIVE_PARTS:
            # The fragment is shown on a top-level page, so its ingress links are relative to ".".
            page_base = request.base if request.base.startswith("/") else "."
            if path == "/live/dashboard":
                dash_session = self.access.session(request.cookie, request.scope)
                unlocked = bool(dash_session and dash_session.authenticated)
                html = dashboard_live_html(page_base, pin_unlocked=unlocked, csrf=dash_session.csrf if unlocked else "")
            else:
                html = LIVE_PARTS[path](page_base, request.params)
            # The browser sends the version it shows; an unchanged block is not sent again
            # (keeps refreshes small while nothing changed).
            version = hashlib.sha256(html.encode("utf-8")).hexdigest()[:16]
            data = {"v": version, "app": APP_VERSION, "same": True} if request.params.get("v", [""])[0] == version else {"v": version, "app": APP_VERSION, "html": html}
            return Response(200, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        if path in ASSETS:
            response = ASSETS[path](request)
            cache = "private, max-age=86400" if path == "/manifest.webmanifest" else "public, max-age=86400"
            response.headers["Cache-Control"] = cache
            return response
        dash_session = self.access.session(request.cookie, request.scope) if path == "/" else None
        dash_unlocked = bool(dash_session and dash_session.authenticated)
        pages = {
            "/": lambda: render_dashboard_page(
                request.base,
                request.params,
                self.runtime.config_error,
                pin_unlocked=dash_unlocked,
                csrf=dash_session.csrf if dash_unlocked else "",
            ),
            "/statistics": lambda: render_statistics_page(request.base, request.params,
                                                            lock_button=render_lock_button(request.base),
                                                            open_http=not request.trusted_ingress and not request.secure),
            "/settings": lambda: render_settings_page(request.base, request.params,
                                                       lock_button=render_lock_button(request.base),
                                                       pin_change=render_pin_change_link(request.base, request.trusted_ingress),
                                                       open_http=not request.trusted_ingress and not request.secure),
            "/restarting": lambda: render_restart_page(request.base, request.params),
            "/settings/restarting": lambda: render_restart_page(request.base, request.params),
        }
        if path not in pages:
            return NOT_FOUND
        return Response(200, pages[path](), HTML)

    def _providers(self):
        service = getattr(self.runtime, "service", None)
        if service is not None:
            return service.monitor.providers
        if self._spare_providers is None:  # the monitor is not running (configuration error)
            self._spare_providers = ProviderSet()
        return self._spare_providers

    def _post(self, request: Request, path: str) -> Response:
        if path == "/settings/check":
            form = self._form(request)
            job = form.get("job", [""])[0]
            result = link_check_result(job) if job else {"job": start_link_check(form.get("url", [""])[0], self._providers())}
            return Response(200, json.dumps(result, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        if path == "/settings/check-card":
            form = self._form(request)
            card_id = form.get("card_id", [""])[0].strip()
            handler = getattr(self.runtime, "check_card_now", None)
            ok, message = handler(card_id) if callable(handler) else (False, "Anlık kontrol şu an kullanılamıyor.")
            if form.get("ajax") == ["1"]:
                return Response(
                    200 if ok else 400,
                    json.dumps({"ok": ok, "message": message}, ensure_ascii=False).encode("utf-8"),
                    "application/json; charset=utf-8",
                )
            return redirect(request, "settings", saved="ok" if ok else "fail", msg=message)
        if path == "/settings/import-cards":
            ok, message = handle_cards_import(request.body)
            refresh_public_options()
            clear_dashboard_cache()
            if not ok:
                return redirect(request, "settings", saved="fail", msg=message)
            return redirect(request, "restarting", msg=message, return_to_main="1")
        clear_dashboard_cache()
        if path == "/settings/save":
            ok, message = handle_settings_save(request.body)
            refresh_public_options()
            if not ok:
                return redirect(request, "settings", saved="fail", msg=message)
            return redirect(request, "restarting", msg=message, return_to_main="1")
        if path == "/restart":
            ok, message = handle_restart()
            return redirect(request, "restarting", msg=message, return_to_main="1") if ok else redirect(request, "settings", saved="fail", msg=message)
        if path in {"/reset-statistics", "/reset-errors"}:
            ok, message = self.runtime.reset_statistics()
            clear_statistics_cache()
            if not ok:
                return redirect(request, "statistics", saved="fail", msg=message)
            return redirect(request, "restarting", msg=message, return_to_main="1")
        actions = {
            "/test-pushover": ("test", send_test_notification),
            "/reset-notifications": ("reset", self.runtime.reset_notifications),
            "/reset-price-history": ("history", self.runtime.reset_price_history),
        }
        if path not in actions:
            return NOT_FOUND
        _, action = actions[path]
        ok, message = action()
        if ok and path == "/test-pushover" and getattr(self.runtime, "service", None):
            self.runtime.service.monitor.delivery.retry_failed()
        return redirect(request, "settings", saved="ok" if ok else "fail", msg=message)


def make_handler(router: Router, public_only: bool):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Hermes"
        sys_version = ""

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def _read_post_body(self, length: int) -> Optional[bytes]:
            deadline = time.monotonic() + 15.0
            chunks = []
            remaining = length
            while remaining > 0:
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                self.connection.settimeout(left)
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    return None
                chunks.append(chunk)
                remaining -= len(chunk)
            return b"".join(chunks)

        def _respond(self, method: str, *, send_body: bool = True) -> None:
            body = b""
            if method == "POST":
                try:
                    length = int(self.headers.get("Content-Length", "0") or 0)
                    if not 0 <= length <= 1024 * 1024:
                        self.send_error(413)
                        return
                except ValueError:
                    self.send_error(400)
                    return
                try:
                    read = self._read_post_body(length)
                except (TimeoutError, OSError):
                    read = None
                if read is None:
                    self.send_error(408)
                    return
                body = read
            request = split_request(self.path, method, body, public_only)
            # The public surface is never meant to be embedded in another page.
            public_surface = public_only or bool(request and request.base.startswith("/public/"))
            if request:
                request.cookie = self.headers.get("Cookie", "")
                ingress_path = self.headers.get("X-Ingress-Path", "")
                request.trusted_ingress = (not public_only and not request.base.startswith("/public/")
                                           and self.client_address[0] == "172.30.32.2"
                                           and bool(re.fullmatch(r"/api/hassio_ingress/[A-Za-z0-9_-]+", ingress_path)))
                request.cookie_path = ingress_path if request.trusted_ingress else "/"
                proto_parts = [p.strip().lower() for p in self.headers.get("X-Forwarded-Proto", "").split(",") if p.strip()]
                request.secure = bool(proto_parts) and proto_parts[-1] == "https"
            try:
                response = router.handle(request) if request else NOT_FOUND
            except Exception as exc:  # noqa: BLE001 - a broken page must not end the server
                # Never log a token path, cookie, submitted PIN or exception value.
                log(f"Panel isteği işlenemedi: {method} | {type(exc).__name__}")
                response = Response(500, "Hermes bu sayfayı şu an hazırlayamadı.\n".encode("utf-8"))
            payload, headers = response.payload, dict(response.headers)
            if (len(payload) >= GZIP_MIN_BYTES and not response.content_type.startswith(("image/png", "font/"))
                    and "gzip" in self.headers.get("Accept-Encoding", "")):
                payload = gzip.compress(payload, compresslevel=6)
                headers.update({"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
            try:
                self.send_response(response.status)
                if payload or response.status != 303:
                    self.send_header("Content-Type", response.content_type)
                    self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", headers.pop("Cache-Control", "no-store"))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                if response.content_type == HTML:
                    csp = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                           "img-src 'self' data:; object-src 'none'; base-uri 'none'")
                    if public_surface:
                        csp += "; frame-ancestors 'none'"
                    self.send_header("Content-Security-Policy", csp)
                elif public_surface:
                    self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
                if public_surface:
                    self.send_header("X-Frame-Options", "DENY")
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                if payload and send_body:
                    self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        def do_GET(self) -> None:  # noqa: N802
            self._respond("GET")

        def do_HEAD(self) -> None:  # noqa: N802
            self._respond("GET", send_body=False)

        def do_POST(self) -> None:  # noqa: N802
            self._respond("POST")

        def log_message(self, _format, *args) -> None:
            return

    return Handler


class _BoundedThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, server_address, RequestHandlerClass, max_workers: int = 32):
        self._worker_slots = threading.BoundedSemaphore(max_workers)
        super().__init__(server_address, RequestHandlerClass)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._worker_slots.release()

    def process_request(self, request, client_address):
        if not self._worker_slots.acquire(timeout=2):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._worker_slots.release()
            raise


def start_server(router: Router, port: int, public_only: bool) -> ThreadingHTTPServer:
    server = _BoundedThreadingHTTPServer(("0.0.0.0", port), make_handler(router, public_only))
    threading.Thread(target=server.serve_forever, name=f"web-{port}", daemon=True).start()
    return server
