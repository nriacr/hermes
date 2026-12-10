(() => {
  const script = document.getElementById('hermes-session-script');
  if (!script) return;
  let deadline = Date.now() + Number(script.dataset.remaining) * 1000;
  let lastTouch = 0;
  let busy = false;
  let statusBusy = false;
  let submitting = false;
  let locking = false;
  let generation = 0;
  document.getElementById('settings-form')?.addEventListener('submit', () => { submitting = true; });
  const lock = () => {
    if (locking) return;
    locking = true;
    document.dispatchEvent(new Event('hermes-session-locked'));
    // Remove sensitive form values before navigating, including on connection loss.
    document.querySelector('main')?.replaceChildren();
    window.location.replace(script.dataset.pinPath);
  };
  const activity = async () => {
    if (locking || busy || Date.now() - lastTouch < 30000) return;
    if (Date.now() >= deadline) { lock(); return; }
    busy = true;
    const reqGen = ++generation;
    try {
      const response = await fetch(script.dataset.touchPath, {
        method: 'POST', cache: 'no-store', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ csrf_token: script.dataset.csrf }),
      });
      if (response.status === 401 || response.status === 403) { lock(); return; }
      if (response.ok) {
        lastTouch = Date.now();
        const nextDeadline = Date.now() + (await response.json()).remaining * 1000;
        if (reqGen >= generation) deadline = Math.max(deadline, nextDeadline);
      }
    } catch (_error) { /* Offline activity cannot extend the server session. */ }
    finally { busy = false; }
  };
  const checkStatus = async () => {
    if (Date.now() >= deadline) { lock(); return; }
    if (document.hidden || locking || statusBusy || submitting) return;
    statusBusy = true;
    const reqGen = generation;
    const controller = window.AbortController ? new AbortController() : null;
    const timer = controller ? window.setTimeout(() => controller.abort(), 5000) : 0;
    try {
      const response = await fetch(script.dataset.statusPath, { cache: 'no-store', credentials: 'same-origin', signal: controller?.signal });
      if (response.status === 401 || response.status === 403) { lock(); return; }
      if (response.ok) {
        const nextDeadline = Date.now() + (await response.json()).remaining * 1000;
        if (reqGen === generation) deadline = nextDeadline;
      }
    } catch (_error) { /* Transient proxy errors or offline state should not wipe unsaved edits. */ }
    finally {
      if (timer) window.clearTimeout(timer);
      statusBusy = false;
    }
  };
  ['pointerdown', 'keydown', 'touchstart'].forEach(name => {
    document.addEventListener(name, event => { if (event.isTrusted) activity(); }, { passive: true });
  });
  window.setInterval(checkStatus, 15000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) checkStatus(); });
  window.addEventListener('pageshow', event => { if (event.persisted) window.location.reload(); });
})();
