(() => {
  const mobile = matchMedia('(max-width: 47.99rem)');
  let swipe;

  function cancel() {
    swipe?.hint.remove();
    swipe = null;
  }

  document.addEventListener('pointerdown', event => {
    cancel();
    if (!mobile.matches || !event.isPrimary || event.pointerType !== 'touch') return;
    // Leave the screen edges to the browser's back/forward gestures.
    if (event.clientX < 32 || event.clientX > innerWidth - 32) return;
    const card = event.target.closest('[data-swipe-watch]');
    if (!card || event.target.closest('button,a,input,select,textarea,label,dialog,.fixed,[contenteditable]')) return;
    if (card.closest('[aria-busy=true]') || document.querySelector('.episode-stream[data-saving]')) return;
    if (document.getElementById('season-watch-refresh')?.dataset.busy) return;
    const hint = document.createElement('span');
    hint.className = 'watch-swipe-hint';
    hint.setAttribute('aria-hidden', 'true');
    const rect = card.getBoundingClientRect();
    hint.style.top = Math.min(rect.height - 30, Math.max(30, event.clientY - rect.top)) + 'px';
    swipe = {
      card, hint, id:event.pointerId, x:event.clientX, y:event.clientY,
      threshold:Math.min(126, Math.max(88, rect.width * .32)),
    };
  }, {passive:true});

  document.addEventListener('pointermove', event => {
    if (!swipe || event.pointerId !== swipe.id) return;
    const {card, hint, x, y, threshold} = swipe;
    const dx = event.clientX - x;
    const dy = Math.abs(event.clientY - y);
    if (dx < -10 || dy > 40 || (dy > 12 && dy * 1.6 > dx)) return cancel();
    if (!hint.isConnected) {
      if (dx < 15) return;
      card.append(hint);
      card.setPointerCapture(event.pointerId);
    }
    const ready = dx >= threshold;
    hint.classList.toggle('ready', ready);
    hint.textContent = ready ? 'Release to mark watched' : 'Swipe to mark watched';
    hint.style.setProperty('--swipe', Math.max(0, Math.min(1, dx / threshold)));
  }, {passive:true});

  document.addEventListener('pointercancel', cancel);
  window.addEventListener('blur', cancel);
  document.addEventListener('pointerup', event => {
    if (!swipe || event.pointerId !== swipe.id) return;
    const {card, hint, x, y, threshold} = swipe;
    const ready = hint.classList.contains('ready') && event.clientX - x >= threshold
      && Math.abs(event.clientY - y) <= 40;
    cancel();
    if (!ready || !card.isConnected || !card.matches('[data-swipe-watch]')) return;
    // Reuse the same save, confirmation and undo flow as the watch buttons.
    const button = card.querySelector('[data-quick-video]');
    if (button) button.click();
    else card.querySelector('[data-watch-date-form]')?.dispatchEvent(new Event('quick-watch'));
  });

  // Channel details use year filters and pagination rather than season fragments.
  window.refreshChannelWatches = async token => {
    const list = document.querySelector('.episode-stream');
    list.dataset.saving = 'true';
    try {
      const response = await fetch(location.href, {cache:'no-store'});
      if (!response.ok) throw new Error();
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const updated = page.querySelector('.episode-stream');
      if (!updated) throw new Error();
      const progress = document.querySelector('[data-tracking-progress]');
      const next = page.querySelector('[data-tracking-progress]');
      if (progress && next) progress.textContent = next.textContent;
      htmx.swap(list, updated.outerHTML, {swapStyle:'outerHTML'});
    } catch {
      list.replaceChildren();
      const reload = document.createElement('a');
      reload.href = location.href;
      reload.textContent = 'Changes saved. Reload videos';
      list.append(reload);
    }
    if (token) window.offerWatchUndo(token, () => window.refreshChannelWatches(null));
  };
})();
