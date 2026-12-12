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
      undo.onclick = async () => {
        undo.disabled = true;
        await action();
        toast.remove();
      };
    }
    stack.append(toast);
    activate(toast, action ? 10000 : level === 'error' ? 0 : 4000);
  }

  window.offerWatchUndo = (token, refresh) => {
    stack.querySelector('.undo-watch')?.remove();
    if (!token) return;
    notify('Marked watched', 'success', async () => {
      try {
        const csrfmiddlewaretoken = document.querySelector('[name=csrfmiddlewaretoken]').value;
        const response = await fetch(document.body.dataset.undo, {
          method: 'POST', body: new URLSearchParams({token, csrfmiddlewaretoken})
        });
        if (response.status !== 204) throw new Error();
      } catch {
        notify('Could not undo. Check your history.', 'error');
        return;
      }
      notify('Watch removed', 'info');
      try {
        if (!refresh || await refresh() === false) location.reload();
      } catch {
        location.reload();
      }
    });
  };

  document.addEventListener('htmx:afterRequest', event => {
    if (!event.detail.successful) return;
    const token = event.detail.xhr.getResponseHeader('X-Undo-Watch');
    if (!token) return;
    const filters = document.getElementById('youtube-filter-form');
    window.offerWatchUndo(token, filters && (() => filters.requestSubmit()));
  });
})();
