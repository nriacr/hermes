"""The monitoring loop and the actions the web panel hands to it.

Only this loop writes `state.json` while Hermes runs. Panel actions are queued
and applied between cycles, so a reset can never be overwritten by a cycle
that loaded the state earlier.
"""

import contextlib
import queue
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

from ..constants import APP_VERSION, PRIORITY_INTERVAL_SECONDS, SITE_TOGG
from ..history import History
from ..homeassistant import HomeAssistantBridge
from ..logging_utils import log
from ..models import HermesConfig
from ..notifier import Pushover
from ..providers.base import in_night_window
from ..providers.registry import ProviderSet
from ..storage import file_lock, load_json, save_json
from ..utils import PROCESS_STARTED_AT, local_now, site_label
from .network import NETWORK_COMPONENT
from . import scheduling, state as state_ops, summary
from .alerts import SILENT_GUARD_KINDS, quiet_hours
from .stall import StallWatch, stall_threshold
from .cycle import DataFiles, Monitor

# A cycle running longer than this is considered stuck; /health then fails so
# the Supervisor watchdog restarts Hermes.
STUCK_CYCLE_SECONDS = 3 * 60 * 60
READ_INCIDENTS = {"read", "partial"}


def reset_notifications(files: DataFiles) -> int:
    with file_lock(files.state):
        state = load_json(files.state, {})
        state = state if isinstance(state, dict) else {}
        count = state_ops.clear_notification_suppression(state)
        save_json(files.state, state)
    log(f"Bildirim susturma hafızası sıfırlandı: kayıt={count}")
    return count


def reset_price_history(files: DataFiles) -> int:
    with file_lock(files.state):
        state = load_json(files.state, {})
        state = state if isinstance(state, dict) else {}
        count = state_ops.clear_price_history(state)
        save_json(files.state, state)
    summary.reset_summary_price_ranges(files.summary)
    History.at(files.database).clear_prices()
    log(f"Min/maks fiyat geçmişi sıfırlandı: alan={count}")
    return count


def reset_statistics(files: DataFiles) -> int:
    count = History.at(files.database).clear_statistics()
    log(f"İstatistik geçmişi sıfırlandı: okuma={count}")
    return count


@dataclass
class Command:
    name: str
    apply: Callable[[DataFiles], Any]
    # Start a cycle right after the command (e.g. re-check after a reset).
    run_cycle: bool = False
    done: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: Optional[BaseException] = None

    def wait(self, timeout: float) -> bool:
        return self.done.wait(timeout)


COMMANDS: Dict[str, Callable[[], Command]] = {
    "reset_notifications": lambda: Command("reset_notifications", reset_notifications, run_cycle=True),
    "reset_price_history": lambda: Command("reset_price_history", reset_price_history),
}


class MonitorService:
    def __init__(self, config: HermesConfig, files: Optional[DataFiles] = None, providers: Optional[ProviderSet] = None,
                 notifier: Optional[Pushover] = None, home_assistant: Optional[HomeAssistantBridge] = None) -> None:
        self.config = config
        self.files = files or DataFiles()
        self._commands: "queue.Queue[Command]" = queue.Queue()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self.monitor = Monitor(config, providers=providers, notifier=notifier, files=self.files, sleep=self._sleep,
                               should_stop=self._stop.is_set, startup_scan=True,
                               home_assistant=home_assistant if home_assistant is not None else HomeAssistantBridge())
        # Set when the loop has ended; until then panel actions are queued.
        self.finished = False
        self.cycle_started_at: Optional[float] = None
        self._immediate_sites: set[str] = set()
        self._immediate_lock = threading.Lock()

    # -- control from other threads ------------------------------------------

    def check_card_now(self, tracking_id: str) -> tuple[bool, str]:
        sites = self.monitor.request_card_check(tracking_id)
        if not sites:
            return False, "Aktif takip kartı bulunamadı (kart pasif olabilir veya henüz kaydedilmemiş)."
        with self._immediate_lock:
            self._immediate_sites.update(sites)
        self._wake.set()
        log(f"Tek kart anlık kontrol istendi (yeniden başlatmadan): kart={tracking_id} | siteler={','.join(sites)}")
        return True, "Kart hemen kontrol sırasına alındı (Hermes yeniden başlatılmadı)."

    def submit(self, name: str) -> Command:
        command = COMMANDS[name]()
        self._commands.put(command)
        self._wake.set()
        return command

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self.monitor.delivery.stop()

    def health(self) -> tuple[bool, str]:
        if self.finished:
            return False, "izleyici çalışmıyor"
        started = self.cycle_started_at
        if started is not None and time.monotonic() - started > STUCK_CYCLE_SECONDS:
            return False, "çevrim çok uzun sürdü"
        for site, since in getattr(self, "site_started", {}).copy().items():
            last_progress = max(since, self.monitor.diagnostics.progress.get(site, since))
            if time.monotonic() - last_progress > self.monitor.providers[site].progress_timeout_seconds:
                return False, f"{site} okuyucusu ilerlemiyor"
        if self.monitor.delivery.failed_since is not None and time.monotonic() - self.monitor.delivery.failed_since > 60:
            return False, "bildirim kuyruğu ilerlemiyor"
        if self.monitor.history._failed:
            return False, "çalışma kayıtları yazılamıyor"
        if self.monitor.delivery.thread is not None and not self.monitor.delivery.thread.is_alive():
            return False, "bildirim göndericisi durdu"
        return True, "ok"

    def _check_stalls(self, stall: StallWatch, sites, now: float) -> None:
        """Tell the user once when a site reads nothing successfully for a long time (see monitor/stall.py)."""
        thresholds = {}
        clock = local_now()
        bridge = self.monitor.home_assistant
        for site in sites:
            watches = [watch for watch in self.config.watches if watch.active and watch.site == site]
            if site == SITE_TOGG:
                watches = [watch for watch in watches if not in_night_window(watch, clock)]
                if not watches:
                    if stall.pause(site):
                        log("Togg gece modunda; okuma uyarısı beklemede.")
                        if bridge and bridge.enabled:
                            bridge.clear_problem(f"stall:{site}")
                    continue
                stall.resume(site, now)
            longest = max((max(self.config.interval_seconds, PRIORITY_INTERVAL_SECONDS.get(scheduling.watch_priority(watch), 0))
                           for watch in watches), default=0)
            thresholds[site] = stall_threshold(longest)
        with self.monitor._lock:
            guards = state_ops.guard_store(self.monitor._state)
            silent = [site for site in sites if (guards.get(state_ops.site_guard_key(site)) or {}).get("kind") in SILENT_GUARD_KINDS]
        began, recovered = stall.update(now, self.monitor.diagnostics.last_success, thresholds, silent)
        for site in recovered:
            log(f"{site} yeniden başarılı okuyor (takılma sona erdi).")
            if bridge and bridge.enabled:
                bridge.clear_problem(f"stall:{site}")
        for site in began:
            log(f"{site} uzun süredir başarılı okuma yapamıyor (eşik {round(thresholds[site] / 60)} dk).")
        for site, since in stall.stalled.items():
            minutes = round((now - since) / 60)
            message = (f"{site_label(site)} {minutes} dakikadır başarılı okuma yapamıyor. Diğer siteler çalışıyor. "
                       "Ayrıntı Hermes panelinde (Tanı).")
            if bridge and bridge.enabled and site in began:
                bridge.persistent_problem(f"stall:{site}", message)
            if site not in stall.notified and not quiet_hours(clock):
                self.monitor.delivery.send("Hermes takip uyarısı", message, event_id=f"stall:{site}:{round(time.time() - (now - since))}", quiet=True)
                stall.notified.add(site)

    # -- the loop -------------------------------------------------------------

    def _sleep(self, seconds: float) -> None:
        """Request pacing that ends early when Hermes stops."""
        self._stop.wait(seconds)

    def _apply_commands(self) -> bool:
        run_now = False
        while True:
            try:
                command = self._commands.get_nowait()
            except queue.Empty:
                return run_now
            try:
                command.result = command.apply(self.files)
            except Exception as exc:  # noqa: BLE001
                command.error = exc
                log(f"Panel işlemi uygulanamadı: {command.name} | {exc}")
            finally:
                command.done.set()
            run_now = run_now or command.run_cycle

    def _publish_incidents(self, active_watches, communicated, access_paused):
        diagnostics = self.monitor.diagnostics
        bridge = self.monitor.home_assistant
        connected = bridge and bridge.enabled
        critical = {}
        for item in diagnostics.active():
            identity = item["id"]
            alert = diagnostics.needs_attention(item)
            if item["kind"] in READ_INCIDENTS:
                if item["component"] not in active_watches:
                    communicated.pop(identity, None)
                    # Keep the episode open until HA accepted the dismissal, so it can be retried after restart.
                    if alert and connected and not bridge.clear_problem(identity):
                        continue
                    diagnostics.close_untracked_read(identity)
                    log(f"Takip kapalı; eski okuma kaydı kapatıldı: {identity}")
                    continue
                if item["updated"] < PROCESS_STARTED_AT.timestamp():
                    continue
            if alert:
                critical[identity] = item

        if not connected:
            return
        for identity, item in critical.items():
            if access_paused and item["kind"] in READ_INCIDENTS:
                continue
            if communicated.get(identity) == item["opened"]:
                continue
            if item["kind"] in READ_INCIDENTS:
                watch = active_watches[item["component"]]
                failure = next(iter(item["context"].get("failures") or []), {})
                name = watch.name or failure.get("product_title") or item["context"].get("watch_name") or "Takip kartı"
                variant = str(failure.get("variant") or "").strip()
                label = f"{name[:100]} ({variant[:50]})" if any(c.isalnum() for c in variant) else name[:100]
                reason = " ".join(str(failure.get("reason") or item["detail"] or "Okuma hatası").split())[:240]
                message = (f"{site_label(watch.site)} · {label} son denemede de okunamadı. "
                           f"{reason} Ayrıntı Hermes panelinde.")
            elif item["component"] == "delivery":
                message = ("Bildirim gönderimi durdu. Pushover ayarlarını ve kotanı kontrol et. "
                           "Ürün kontrolleri devam ediyor; sorunlu bildirim kaydı korunuyor.")
            else:
                message = ("Bir sitenin kontrolü tekrar tekrar tamamlanamadı. Diğer siteler çalışmaya devam ediyor. "
                           "Sınırlı yeniden deneme yapıldı; kayıt geliştirici incelemesi için saklandı.")
            if item["kind"] == "round":
                self.monitor.delivery.send("Hermes takip uyarısı", message,
                    event_id=f"incident:{identity}:{item['opened']}", quiet=True)
            if bridge.persistent_problem(identity, message):
                communicated[identity] = item["opened"]
        for identity in set(communicated) - set(critical):
            if bridge.clear_problem(identity):
                communicated.pop(identity)

    def run(self) -> None:
        log(f"Servis başladı. Hermes v{APP_VERSION} | Bağımsız site kuyrukları")
        completions = queue.Queue()
        workers = {}
        active_watches = {state_ops.watch_key(watch): watch for watch in self.config.watches if watch.active}
        sites = sorted({watch.site for watch in active_watches.values()})
        next_due = {site: 0.0 for site in sites}
        failures = {site: 0 for site in sites}
        self.site_started = {}
        self.monitor.delivery.start()
        self.monitor.cart.start()
        maintenance_at = 0.0
        diagnostics_at = 0.0
        # Before any new reads, remember notices an earlier process may have left in HA.
        communicated = {item["id"]: None for item in self.monitor.diagnostics.active()
                        if item["kind"] in READ_INCIDENTS and self.monitor.diagnostics.needs_attention(item)}
        stall = StallWatch(time.monotonic())
        modem_at = 0.0
        access_valid_until = 0.0
        stall_after = 0.0
        bridge = self.monitor.home_assistant
        if bridge and bridge.enabled:
            self.monitor.diagnostics.recover(NETWORK_COMPONENT, "Hermes yeniden başladı; modem durumu yeniden okunuyor.")

        def refresh_access(now):
            nonlocal access_valid_until, stall_after
            previous = self.monitor.access
            access = bridge.modem_access()
            if access.state != "unknown":
                access_valid_until = now + 15
            elif previous.paused and now < access_valid_until:
                return
            self.monitor.access = access
            if previous.state == access.state and previous.operation == access.operation:
                bridge.publish_access(access)
                return
            if access.paused:
                if previous.paused:
                    self.monitor.diagnostics.recover(NETWORK_COMPONENT, access.label)
                self.monitor.diagnostics.incident(NETWORK_COMPONENT, "network", access.label,
                                                  context={"modem": access.evidence()})
            elif previous.paused:
                message = "İnternet erişimi doğrulandı" if access.state == "online" else "Modem durumu doğrulanamadı"
                self.monitor.diagnostics.recover(NETWORK_COMPONENT, message)
                stall_after = now + 60
            else:
                message = "Modem durumu alındı" if access.state == "online" else "Modem durumu doğrulanamadı"
            bridge.publish_access(access)
            log(f"Modem erişim durumu: {access.label or message} | {access.evidence()}")

        def work(site):
            error = None
            try:
                self.monitor.run_cycle(site)
            except Exception as exc:  # noqa: BLE001 - one queue cannot end another
                error = exc
                log(f"{site} kontrolü tamamlanamadı: {type(exc).__name__}")
                with contextlib.suppress(Exception):  # storage failure is surfaced by health too
                    self.monitor.diagnostics.incident(site, "round", traceback.format_exc(), "Sınırlı yeniden deneme")
            finally:
                completions.put((site, error))

        try:
            while not self._stop.is_set():
                now = time.monotonic()
                with self._immediate_lock:
                    immediate = set(self._immediate_sites)
                    self._immediate_sites.clear()
                for site in immediate:
                    if site in next_due:
                        next_due[site] = 0.0
                while True:
                    try:
                        site, error = completions.get_nowait()
                    except queue.Empty:
                        break
                    workers.pop(site).join()
                    self.site_started.pop(site, None)
                    failures[site] = min(failures[site] + 1, 6) if error else 0
                    if not error and self.monitor.has_pending_check_now(site):
                        next_due[site] = 0.0
                    elif not error and self.monitor.has_pending_recheck(site):
                        next_due[site] = now + 5.0
                    else:
                        next_due[site] = now + max(self.config.interval_seconds, min(300, 5 * 2 ** failures[site]) if error else 0)
                # Destructive panel commands never race a reader. Work is deferred briefly to apply them.
                if not workers and not self._commands.empty():
                    with self.monitor._lock:
                        run_now = self._apply_commands()
                        self.monitor._state = self.monitor.load_state()
                    if run_now:
                        next_due = {site: 0.0 for site in sites}
                if bridge and bridge.enabled and now >= modem_at:
                    refresh_access(now)
                    modem_at = time.monotonic() + 5
                access_paused = self.monitor.access.paused
                if now >= diagnostics_at:
                    self._publish_incidents(active_watches, communicated, access_paused)
                    if not access_paused and now >= stall_after:
                        try:
                            self._check_stalls(stall, sites, now)
                        except Exception as exc:  # noqa: BLE001 - an optional notice never stops the monitor
                            log(f"Yardımcı kontrol hatası: {type(exc).__name__}: {exc}")
                    diagnostics_at = now + 5
                if now >= maintenance_at:
                    try:
                        self.monitor.diagnostics.prune()
                        self.monitor.delivery.prune()
                    except Exception as exc:  # noqa: BLE001 - maintenance error must not stop monitoring
                        log(f"Günlük veritabanı bakımı tamamlanamadı: {exc}")
                    maintenance_at = now + 86400
                for site in sites:
                    if access_paused or site in workers or now < next_due[site] or (not self._commands.empty() and workers):
                        continue
                    thread = threading.Thread(target=work, args=(site,), name=f"hermes-{site}-round", daemon=True)
                    workers[site] = thread
                    self.site_started[site] = now
                    thread.start()
                self.cycle_started_at = min(self.site_started.values()) if self.site_started else None
                self._wake.wait(0.5)
                self._wake.clear()
        finally:
            self.finished = True
            self._shutdown(list(workers.values()))
            log("İzleyici durdu.")

    def _shutdown(self, workers, budget=60):
        """One deadline for readers and cleanup, below Supervisor's 90-second limit."""
        self.stop()
        deadline = time.monotonic() + budget
        for thread in workers:
            thread.join(timeout=max(0, deadline-time.monotonic()))
        if any(thread.is_alive() for thread in workers):
            log("Kapanış süresi doldu; bitmemiş işler sonraki açılışta toparlanacak, kayıtlar korundu.")
            return
        cleanup = threading.Thread(target=self.monitor.close, kwargs={"shutdown": True}, daemon=True)
        cleanup.start()
        cleanup.join(timeout=max(0, deadline-time.monotonic()))
        if cleanup.is_alive():
            log("Kapanış temizliği süre sınırında; kalıcı bildirim kuyruğu korundu.")
