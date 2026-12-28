(() => {
  const panel = document.querySelector('.premiere[data-status]');
  if (!panel) return;
  const scheduled = Number(panel.dataset.scheduled) * 1000;
  const date = panel.querySelector('.premiere-date');
  const badge = panel.querySelector('.premiere-badge');
  const serverDate = new Intl.DateTimeFormat('sv-SE', {
    timeZone: panel.dataset.zone, year: 'numeric', month: '2-digit', day: '2-digit',
  });
  let timer, checking = false;
  async function check() {
    clearTimeout(timer);
    if (document.hidden || checking || !panel.isConnected) return;
    const remaining = scheduled - Date.now();
    const note = panel.querySelector('[data-wrapped-wait]');
    if (remaining > 0) {
      const days = Math.round((Date.parse(serverDate.format(scheduled)) -
        Date.parse(serverDate.format(Date.now()))) / 86400000);
      if (days > 0) {
        note.textContent = `${days} day${days === 1 ? '' : 's'} to go`;
      } else {
        badge.textContent = 'Almost ready';
        note.textContent = 'This page will refresh when your recap is ready.';
      }
      timer = setTimeout(check, Math.min(remaining, 3600000));
      return;
    }
    badge.textContent = 'Almost ready';
    checking = true;
    try {
      const response = await fetch(panel.dataset.status, {cache: 'no-store'});
      if (!response.ok || response.redirected) throw new Error();
      const state = await response.json();
      if (state.ready) {
        location.reload();
        return;
      }
      date.textContent = state.failed ? 'Generation was delayed.' : 'Your Wrapped is being prepared.';
      note.textContent = state.failed
        ? 'Yamtrack will retry automatically.'
        : 'This page will refresh when your recap is ready.';
    } catch {
      note.textContent = 'Unable to check progress. Retrying shortly.';
    } finally {
      checking = false;
    }
    timer = setTimeout(check, 30000);
  }
  document.addEventListener('visibilitychange', check);
  check();
})();
