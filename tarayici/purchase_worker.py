#!/usr/bin/python3
"""Execute a narrowly-scoped Hermes checkout preview in the local browser.

There is deliberately no HTTP control endpoint.  A future Hermes release writes
validated jobs to the shared Home Assistant volume.  This worker accepts only a
single Amazon product URL and stops before Amazon's final order button.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

import websocket


ROOT = Path("/share/hermes-auto-buy")
INBOX = ROOT / "inbox"
DONE = ROOT / "done"
FAILED = ROOT / "failed"
JOB_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
AMAZON_HOST = "www.amazon.com.tr"
AMAZON_PATHS = ("/dp/", "/gp/product/")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def prepare_folders() -> None:
    for folder in (INBOX, DONE, FAILED):
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)


def valid_job(raw: object) -> tuple[str, str, str]:
    if not isinstance(raw, dict):
        raise ValueError("job must be an object")
    job_id = str(raw.get("id") or "")
    if not JOB_ID.fullmatch(job_id):
        raise ValueError("invalid job id")
    action = str(raw.get("action") or "")
    if action == "empty_cart":
        return job_id, action, ""
    if action == "checkout_status":
        return job_id, action, ""
    if action != "checkout_preview":
        raise ValueError("unsupported action")
    url = str(raw.get("url") or "")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != AMAZON_HOST
        or not parsed.path.startswith(AMAZON_PATHS)
    ):
        raise ValueError("unsupported Amazon product URL")
    return job_id, action, url


class DevTools:
    def __init__(self) -> None:
        targets = json.loads(urlopen("http://127.0.0.1:9222/json/list", timeout=3).read())
        page = next((item for item in targets if item.get("type") == "page"), None)
        if not page:
            raise RuntimeError("browser page not ready")
        self.socket = websocket.create_connection(
            page["webSocketDebuggerUrl"], timeout=10, origin="http://localhost"
        )
        self.sequence = 0

    def call(self, method: str, params: dict | None = None) -> dict:
        self.sequence += 1
        command_id = self.sequence
        self.socket.send(json.dumps({"id": command_id, "method": method, "params": params or {}}))
        while True:
            response = json.loads(self.socket.recv())
            if response.get("id") == command_id:
                if "error" in response:
                    raise RuntimeError(response["error"].get("message", "DevTools error"))
                return response.get("result", {})

    def close(self) -> None:
        self.socket.close()

    def evaluate(self, expression: str) -> object:
        result = self.call(
            "Runtime.evaluate",
            {"expression": expression, "awaitPromise": True, "returnByValue": True},
        )
        return result.get("result", {}).get("value")


def wait_for_page(browser: DevTools, timeout: int = 20) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = browser.evaluate("document.readyState")
        if state in {"interactive", "complete"}:
            return
        time.sleep(0.5)
    raise TimeoutError("Amazon page did not load")


def checkout_preview(url: str) -> str:
    browser = DevTools()
    try:
        browser.call("Page.navigate", {"url": url})
        wait_for_page(browser)
        added = browser.evaluate(
            """(() => {
                const button = document.querySelector('#add-to-cart-button');
                if (!button || button.disabled || button.getAttribute('aria-disabled') === 'true') return false;
                button.click();
                return true;
            })()"""
        )
        if added is not True:
            raise RuntimeError("add-to-cart button unavailable")
        time.sleep(4)
        browser.call("Page.navigate", {"url": "https://www.amazon.com.tr/gp/cart/view.html/ref=nav_cart"})
        wait_for_page(browser)
        progressed = browser.evaluate(
            """(() => {
                const selectors = [
                  '#sc-proceed-to-checkout-announce',
                  'input[name="proceedToRetailCheckout"]',
                  'a[name="proceedToRetailCheckout"]',
                  '[data-feature-id="proceed-to-checkout-action"] input'
                ];
                const button = selectors.map((selector) => document.querySelector(selector)).find(Boolean);
                if (!button || button.disabled || button.getAttribute('aria-disabled') === 'true') return false;
                button.click();
                return true;
            })()"""
        )
        if progressed is not True:
            raise RuntimeError("checkout button unavailable")
        time.sleep(5)
        current_url = str(browser.evaluate("location.href") or "")
        if "/gp/cart/" in current_url:
            raise RuntimeError("checkout page did not open")
        # The worker never evaluates or clicks Amazon's final order control.
        return urlsplit(current_url).path or "/"
    finally:
        browser.close()


def empty_cart() -> int:
    """Remove cart items only; never follow a checkout control."""
    browser = DevTools()
    try:
        browser.call("Page.navigate", {"url": "https://www.amazon.com.tr/gp/cart/view.html/ref=nav_cart"})
        wait_for_page(browser)
        removed = 0
        for _ in range(30):
            clicked = browser.evaluate(
                """(() => {
                    const selectors = [
                      'input[data-action="delete"]',
                      '[data-action="delete"] input',
                      'input[name^="submit.delete."]',
                      'button[data-action="delete"]'
                    ];
                    let button = selectors.map((selector) => document.querySelector(selector)).find(Boolean);
                    if (!button) {
                      button = [...document.querySelectorAll('button, input, a, span')].find((element) => {
                        const label = String(element.value || element.textContent || element.getAttribute('aria-label') || '')
                          .trim().toLocaleLowerCase('tr-TR');
                        return label === 'sil';
                      });
                    }
                    if (!button) return false;
                    button.click();
                    return true;
                })()"""
            )
            if clicked is not True:
                break
            removed += 1
            time.sleep(1.5)
        return removed
    finally:
        browser.close()


def checkout_status() -> dict[str, bool]:
    """Report only whether Amazon rendered checkout sections, never their contents."""
    browser = DevTools()
    try:
        title = str(browser.evaluate("document.title") or "").casefold()
        text = str(browser.evaluate("document.body ? document.body.innerText : ''") or "").casefold()
        page = str(browser.evaluate("location.pathname") or "")
        return {
            "checkout_page": page.startswith("/checkout/"),
            "address_section": any(marker in text for marker in ("teslimat adres", "teslimat adresi", "adres seç")),
            "payment_section": any(marker in text for marker in ("ödeme yöntemi", "kart bilg", "ödeme bilg")),
            "order_button": "sipariş ver" in text or "siparişi ver" in text,
            "amazon_checkout_title": "amazon" in title,
        }
    finally:
        browser.close()


def save_result(folder: Path, job_id: str, payload: dict) -> None:
    destination = folder / f"{job_id}.json"
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    os.chmod(temporary, 0o600)
    temporary.replace(destination)


def process(path: Path) -> None:
    try:
        raw = json.loads(path.read_text())
        job_id, action, url = valid_job(raw)
        if action == "empty_cart":
            removed = empty_cart()
            save_result(DONE, job_id, {"id": job_id, "status": "cart_emptied", "at": now(), "removed": removed})
        elif action == "checkout_status":
            save_result(DONE, job_id, {"id": job_id, "status": "checkout_status", "at": now(), **checkout_status()})
        else:
            checkout_path = checkout_preview(url)
            save_result(DONE, job_id, {"id": job_id, "status": "preview_ready", "at": now(), "path": checkout_path})
    except Exception as exc:
        job_id = path.stem if JOB_ID.fullmatch(path.stem) else "invalid"
        save_result(FAILED, job_id, {"id": job_id, "status": "failed", "at": now(), "reason": str(exc)[:160]})
    finally:
        path.unlink(missing_ok=True)


def main() -> None:
    prepare_folders()
    while True:
        for path in sorted(INBOX.glob("*.json")):
            process(path)
        time.sleep(1)


if __name__ == "__main__":
    main()
