(() => {
  const state = { tab: 'watch', filter: 'all', search: '', sort: 'closest' };
  const modal = document.getElementById('ov-modal');
  const sheet = document.getElementById('ov-sheet');
  const region = document.getElementById('live-region');
  if (!modal || !sheet || !region) return;
  const apply = () => {
    if (state.filter !== 'all' && !region.querySelector(`[data-filter="${CSS.escape ? CSS.escape(state.filter) : state.filter}"]`)) {
      state.filter = 'all';
    }
    region.querySelectorAll('[data-tab]').forEach((tab) => tab.setAttribute('aria-selected', String(tab.dataset.tab === state.tab)));
    region.querySelectorAll('.ov-tabs').forEach((bar) => bar.style.setProperty('--i', String([...bar.querySelectorAll('[data-tab]')].findIndex((tab) => tab.dataset.tab === state.tab))));
    region.querySelectorAll('[data-pane]').forEach((pane) => { pane.hidden = pane.dataset.pane !== state.tab; });
    region.querySelectorAll('[data-filter]').forEach((chip) => chip.setAttribute('aria-pressed', String(chip.dataset.filter === state.filter)));
    region.querySelectorAll('[data-watch-sort]').forEach((btn) => btn.setAttribute('aria-pressed', String(btn.dataset.watchSort === state.sort)));
    const searchInput = region.querySelector('[data-watch-search]');
    if (searchInput && searchInput.value !== state.search) searchInput.value = state.search;
    const query = state.search.trim().toLowerCase();
    const customView = Boolean(query) || state.sort !== 'closest';
    // The list opens with a row of the biggest falls and a row of the biggest rises of the chosen site, each offer
    // once; those cards leave the rest of the list.
    const used = new Set();
    ['fall', 'rise'].forEach((kind) => {
      let count = 0;
      region.querySelectorAll(`.ov-mv[data-mv="${kind}"]`).forEach((tile) => {
        const show = !customView && count < 3 && (state.filter === 'all' || tile.dataset.site === state.filter) && !used.has(tile.dataset.k);
        tile.hidden = !show;
        if (show) { count += 1; used.add(tile.dataset.k); }
      });
      region.querySelectorAll(`[data-mv-head="${kind}"]`).forEach((head) => { head.hidden = count === 0; });
    });
    region.querySelectorAll('.ov-tile:not(.ov-mv)').forEach((tile) => {
      const siteOk = state.filter === 'all' || tile.dataset.site === state.filter;
      const textOk = !query || (tile.textContent || '').toLowerCase().includes(query);
      tile.hidden = !siteOk || !textOk || (!customView && used.has(tile.dataset.k));
    });
    const num = (el, key, fallback = 0) => {
      const v = parseFloat(el.dataset[key]);
      return Number.isFinite(v) ? v : fallback;
    };
    const ord = (el, key) => parseInt(el.dataset[key] || '0', 10) || 0;
    region.querySelectorAll('.ov-list').forEach((list) => {
      const tiles = [...list.querySelectorAll(':scope > .ov-tile:not(.ov-mv)')];
      if (tiles.length < 2) return;
      tiles.sort((a, b) => {
        if (state.sort === 'drop') return num(b, 'drop') - num(a, 'drop') || num(a, 'gap') - num(b, 'gap') || ord(a, 'order') - ord(b, 'order');
        return num(a, 'gap') - num(b, 'gap') || ord(a, 'order') - ord(b, 'order');
      });
      tiles.forEach((tile) => list.appendChild(tile));
    });
    region.querySelectorAll('.ov-group').forEach((group) => { group.hidden = !group.querySelector('.ov-tile:not([hidden])'); });
    const watchPane = region.querySelector('[data-pane="watch"]');
    if (watchPane) {
      const groups = [...watchPane.querySelectorAll(':scope > .ov-group')];
      if (groups.length >= 2) {
        const metrics = new Map(groups.map((group) => {
          const visible = [...group.querySelectorAll(':scope .ov-tile:not(.ov-mv):not([hidden])')];
          const tiles = visible.length ? visible : [...group.querySelectorAll(':scope .ov-tile:not(.ov-mv)')];
          const maxDrop = tiles.length ? Math.max(...tiles.map((t) => num(t, 'drop', -Infinity))) : -Infinity;
          const minGap = tiles.length ? Math.min(...tiles.map((t) => num(t, 'gap', Infinity))) : Infinity;
          return [group, { maxDrop, minGap, groupOrder: ord(group, 'groupOrder') }];
        }));
        groups.sort((a, b) => {
          const ma = metrics.get(a);
          const mb = metrics.get(b);
          if (state.sort === 'drop') return mb.maxDrop - ma.maxDrop || ma.minGap - mb.minGap || ma.groupOrder - mb.groupOrder;
          return ma.minGap - mb.minGap || ma.groupOrder - mb.groupOrder;
        });
        groups.forEach((group) => watchPane.appendChild(group));
      }
    }
  };
  const close = () => { modal.hidden = true; sheet.innerHTML = ''; document.documentElement.style.overflow = ''; };
  const open = (card) => {
    const source = card.classList.contains('ov-mv') ? region.querySelector(`.ov-tile:not(.ov-mv)[data-k="${card.dataset.k}"]`) : card;
    const detail = source && source.querySelector('.ov-detail');
    if (!detail) return;
    sheet.style.setProperty('--c', getComputedStyle(card).getPropertyValue('--c'));
    sheet.innerHTML = detail.innerHTML;
    modal.hidden = false;
    document.documentElement.style.overflow = 'hidden';
  };
  const tick = () => {
    if (document.hidden) return;
    const now = Date.now() / 1000;
    region.querySelectorAll('[data-ago]').forEach((el) => {
      const ago = Number(el.dataset.ago);
      if (!Number.isFinite(ago)) return;
      const s = Math.max(0, Math.floor(now - ago));
      const m = Math.floor(s / 60);
      el.textContent = s < 60 ? `${s} sn önce` : m < 60 ? `${m} dk ${s % 60} sn önce` : m < 1440 ? `${Math.floor(m / 60)} sa ${m % 60} dk önce` : `${Math.floor(m / 1440)} gün önce`;
    });
  };
  window.setInterval(tick, 1000);
  document.addEventListener('click', (event) => {
    const target = event.target;
    if (target === modal || target.closest('[data-close]')) return close();
    const range = target.closest('#ov-sheet [data-range]');
    if (range) {
      sheet.querySelectorAll('.ov-tip').forEach((item) => { item.hidden = true; });
      sheet.querySelectorAll('.ov-cross,.ov-cross-dot').forEach((item) => item.setAttribute('opacity', '0'));
      sheet.querySelectorAll('[data-range]').forEach((button) => button.setAttribute('aria-pressed', String(button === range)));
      sheet.querySelectorAll('[data-range-pane]').forEach((pane) => { pane.hidden = pane.dataset.rangePane !== range.dataset.range; });
      return;
    }
    const checkBtn = target.closest('#ov-sheet [data-detail-check-now]');
    if (checkBtn) {
      const status = sheet.querySelector('[data-detail-status]');
      checkBtn.disabled = true;
      if (status) status.textContent = 'Kontrol sırasına alınıyor...';
      const body = new URLSearchParams({ card_id: checkBtn.dataset.detailCheckNow || '', ajax: '1', csrf_token: checkBtn.dataset.csrf || '' });
      fetch(checkBtn.dataset.checkUrl || 'settings/check-card', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body })
        .then((res) => res.json().then((data) => ({ ok: res.ok && data.ok, message: data.message })))
        .then((res) => { if (status) status.textContent = res.message || (res.ok ? 'Sıraya alındı.' : 'Kontrol başlatılamadı.'); })
        .catch(() => { if (status) status.textContent = 'Kontrol isteği gönderilemedi.'; })
        .finally(() => { checkBtn.disabled = false; });
      return;
    }
    if (target.closest('#ov-sheet')) return;
    const sortBtn = target.closest('[data-watch-sort]');
    if (sortBtn) { state.sort = sortBtn.dataset.watchSort || 'closest'; return apply(); }
    const tab = target.closest('[data-tab]');
    if (tab) {
      // While the row is pinned, a new tab starts at its own top instead of mid-list.
      const bar = tab.closest('.ov-tabs');
      const top = bar ? parseFloat(getComputedStyle(bar).top) || 0 : 0;
      const pinned = bar && bar.getBoundingClientRect().top <= top + 1 && window.scrollY > 0;
      state.tab = tab.dataset.tab;
      apply();
      const panes = bar && bar.nextElementSibling;
      if (pinned && panes) window.scrollTo({ top: Math.max(0, window.scrollY + panes.getBoundingClientRect().top - bar.offsetHeight - parseFloat(getComputedStyle(bar).marginBottom) - top) });
      return;
    }
    const chip = target.closest('[data-filter]');
    if (chip) { state.filter = chip.dataset.filter; return apply(); }
    const card = target.closest('[data-open]');
    if (card && !target.closest('a')) open(card);
  });
  region.addEventListener('input', (event) => {
    const search = event.target.closest && event.target.closest('[data-watch-search]');
    if (!search) return;
    state.search = search.value || '';
    apply();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !modal.hidden) close();
    if ((event.key === 'Enter' || event.key === ' ') && event.target.matches && event.target.matches('[data-open]')) { event.preventDefault(); open(event.target); }
  });
  const fmtPrice = (value) => `${Math.round(value).toLocaleString('tr-TR')} TL`;
  const fmtDate = (seconds) => new Date(seconds * 1000).toLocaleString('tr-TR', { day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  // Hovering (or dragging a finger over) the chart shows the price that held at that moment.
  const probe = (event) => {
    const chart = event.target.closest && event.target.closest('.ov-chart');
    const box = sheet.querySelector('.ov-chartbox');
    const tip = box && box.querySelector('.ov-tip');
    if (!chart || !box) { if (tip) tip.hidden = true; sheet.querySelectorAll('.ov-cross,.ov-cross-dot').forEach((item) => item.setAttribute('opacity', '0')); return; }
    const points = JSON.parse(chart.dataset.points || '[]');
    if (!points.length) return;
    const rect = chart.getBoundingClientRect();
    if (!rect.width) return;
    const scale = chart.viewBox.baseVal.width / rect.width;
    const axis = JSON.parse(chart.dataset.span || 'null') || [points[0][0], points[0][2], points[points.length - 1][0], points[points.length - 1][2]];
    const rawX = (event.clientX - rect.left) * scale;
    const x = Math.max(axis[0], Math.min(axis[2], rawX));
    let hit = points[0];
    for (const point of points) { if (point[0] <= x) hit = point; }
    const cross = chart.querySelector('.ov-cross');
    const dot = chart.querySelector('.ov-cross-dot');
    const moment = Math.max(axis[1], Math.min(axis[3], axis[1] + (axis[3] - axis[1]) * ((x - axis[0]) / ((axis[2] - axis[0]) || 1))));
    cross.setAttribute('x1', x); cross.setAttribute('x2', x);
    cross.setAttribute('y1', chart.dataset.top); cross.setAttribute('y2', chart.dataset.bottom);
    dot.setAttribute('cx', x); dot.setAttribute('cy', hit[1]);
    cross.setAttribute('opacity', '1'); dot.setAttribute('opacity', '1');
    let bubble = tip;
    if (!bubble) { bubble = document.createElement('div'); bubble.className = 'ov-tip'; box.appendChild(bubble); }
    bubble.hidden = false;
    const otherPoints = JSON.parse(chart.dataset.pointsB || '[]');
    const firstSmall = document.createElement('small');
    const secondSmall = document.createElement('small');
    secondSmall.textContent = fmtDate(moment);
    if (otherPoints.length) {
      let found = null;
      for (const point of otherPoints) { if (point[0] <= x) found = point; }
      const names = [...sheet.querySelectorAll('.ov-legend span')].map((item) => item.textContent.trim());
      firstSmall.textContent = `${names[0] || ''}: ${fmtPrice(hit[3])}${found ? ` · ${names[1] || ''}: ${fmtPrice(found[3])}` : ''}`;
      bubble.replaceChildren(firstSmall, secondSmall);
    } else {
      bubble.replaceChildren(document.createTextNode(fmtPrice(hit[3])), secondSmall);
    }
    const boxRect = box.getBoundingClientRect();
    const left = Math.max(70, Math.min(boxRect.width - 70, event.clientX - boxRect.left));
    bubble.style.left = `${left}px`;
    bubble.style.top = `${hit[1] / scale + (rect.top - boxRect.top) - 12}px`;
  };
  sheet.addEventListener('pointermove', probe);
  sheet.addEventListener('pointerdown', probe);
  sheet.addEventListener('pointerleave', () => probe({ target: document.body }));
  // The tab row turns light while it is pinned at the top of the screen.
  const pin = () => region.querySelectorAll('.ov-tabs').forEach((bar) => {
    bar.classList.toggle('is-pinned', window.scrollY > 0 && bar.getBoundingClientRect().top <= (parseFloat(getComputedStyle(bar).top) || 0) + 0.5);
  });
  let pinFrame = 0;
  window.addEventListener('scroll', () => { if (!pinFrame) pinFrame = requestAnimationFrame(() => { pinFrame = 0; pin(); }); }, { passive: true });
  window.addEventListener('resize', pin);
  document.addEventListener('hermes-live', apply);
  document.addEventListener('hermes-live', pin);
  apply();
  pin();
  // The entrance animation plays once; later in-place refreshes must not replay it.
  window.setTimeout(() => document.body.classList.remove('ov-first'), 2500);
})();