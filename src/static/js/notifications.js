(() => {
  const stack = document.getElementById('notifications');
  const template = document.getElementById('notification-template');
  if (!stack || !template) return;

  function activate(toast, duration) {
    const close = toast.querySelector('.toast-close');
    function dismiss() {
      if (toast.classList.contains('leaving')) return;
      toast.classList.add('leaving');
      setTimeout(() => toast.remove(), 180);
    }
    close.onclick = dismiss;
    toast.addEventListener('keydown', event => {
      if (event.key === 'Escape') dismiss();
    });
    if (duration) {
      toast.style.setProperty('--lifetime', duration + 'ms');
      toast.classList.add('timed');
      setTimeout(dismiss, duration);
    }
    return dismiss;
  }

  for (const toast of stack.children) {
    activate(toast, ['warning', 'error'].includes(toast.dataset.level) ? 0 : 5000);
  }

  function notify(message, level, action) {
    const toast = template.content.firstElementChild.cloneNode(true);
    toast.dataset.level = level;
    toast.setAttribute('role', level === 'error' ? 'alert' : 'status');
    toast.querySelector('span').textContent = message;
    if (action) {
      toast.classList.add('undo-watch');
      const undo = document.createElement('button');
      undo.type = 'button';
      undo.className = 'toast-undo';
      undo.textContent = 'Undo';
      toast.querySelector('.toast-close').before(undo);
      // A touch immediately after a swipe can arrive without a synthetic click.
      // Accept a stationary single tap and suppress its compatibility click.
      let tap;
      undo.addEventListener('touchstart', event => {
        tap = event.touches.length === 1 ? event.touches[0] : null;
      }, {passive:true});
      undo.addEventListener('touchend', event => {
        const end = event.changedTouches[0];
        if (!tap || tap.identifier !== end.identifier || event.touches.length) return;
        if (Math.hypot(end.clientX - tap.clientX, end.clientY - tap.clientY) > 10) return;
        event.preventDefault();
        undo.click();
      }, {passive:false});
      undo.onclick = async () => {
        if (undo.disabled) return;
        undo.disabled = true;
        await action();
        toast.remove();
      };
    }
    stack.append(toast);
    activate(toast, action ? 10000 : level === 'error' ? 0 : 4000);
  }

  function offerUndo(message, confirmation, url, fields, refresh) {
    notify(message, 'success', async () => {
      try {
        const csrfmiddlewaretoken = document.querySelector('[name=csrfmiddlewaretoken]').value;
        const response = await fetch(url, {
          method: 'POST', body: new URLSearchParams({...fields, csrfmiddlewaretoken})
        });
        if (!response.ok || response.redirected) throw new Error();
      } catch {
        notify('Could not undo. Refresh and check your progress.', 'error');
        return;
      }
      notify(confirmation, 'info');
      try {
        if (!refresh || await refresh() === false) location.reload();
      } catch {
        location.reload();
      }
    });
  }

  window.offerWatchUndo = (token, refresh) => {
    stack.querySelector('.undo-watch')?.remove();
    if (token) offerUndo('Marked watched', 'Watch removed', document.body.dataset.undo, {token}, refresh);
  };

  window.reportEpisodeSkip = (url, number, action, skipId, refresh) => {
    if (!skipId) {
      notify(action === 'restore' ? 'Episode restored' : 'Episode already skipped', 'info');
      return;
    }
    offerUndo('Episode ' + number + ' skipped', 'Episode restored', url, {
      episode_number: number, skip_action: 'restore', skip_id: skipId
    }, refresh);
  };

  document.addEventListener('htmx:afterRequest', event => {
    if (!event.detail.successful) return;
    const token = event.detail.xhr.getResponseHeader('X-Undo-Watch');
    if (!token) return;
    const filters = document.getElementById('youtube-filter-form');
    window.offerWatchUndo(token, filters && (() => filters.requestSubmit()));
  });
})();
