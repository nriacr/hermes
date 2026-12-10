(() => {
  const script = document.getElementById('hermes-restart-script');
  const settingsPath = script?.dataset.settingsPath || '../settings';
  const returnPath = script?.dataset.returnPath || settingsPath;
  const healthPath = script?.dataset.healthPath || '../health';
  const bootId = script?.dataset.bootId || '';
  const statusBox = document.getElementById('restart-status');
  const setStatus = (text) => { if (statusBox) statusBox.textContent = text; };
  let attempts = 0;
  let sawDown = false;

  const waitForHermes = async () => {
    attempts += 1;
    setStatus(`Hermes kontrol ediliyor... Deneme ${attempts}`);
    const controller = window.AbortController ? new AbortController() : null;
    const timer = controller ? window.setTimeout(() => controller.abort(), 5000) : 0;
    try {
      const response = await fetch(`${healthPath}?ts=${Date.now()}`, { cache: 'no-store', signal: controller?.signal });
      const newBoot = response.headers.get('X-Hermes-Boot') || '';
      if (response.ok && (sawDown || !bootId || (newBoot && newBoot !== bootId) || attempts >= 15)) {
        setStatus('Hermes hazır. Sayfa yenileniyor...');
        const separator = returnPath.includes('?') ? '&' : '?';
        window.location.href = `${returnPath}${separator}saved=ok&msg=${encodeURIComponent('Hermes hazır. Ayarlar güncellendi.')}`;
        return;
      }
      if (!response.ok) sawDown = true;
    } catch (_error) {
      sawDown = true;
      setStatus('Hermes yeniden başlıyor, bağlantı bekleniyor...');
    } finally {
      if (timer) window.clearTimeout(timer);
    }
    window.setTimeout(waitForHermes, 2000);
  };

  window.setTimeout(waitForHermes, 6000);
})();