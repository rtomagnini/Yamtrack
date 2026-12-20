(() => {
  const statsLoader = document.getElementById('stats-loading');
  if (statsLoader) {
    document.addEventListener('click', event => {
      if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const link = event.target.closest('a[href]');
      if (!link || link.target || link.origin !== location.origin || link.pathname !== statsLoader.dataset.url) return;
      if (link.hash && location.pathname === link.pathname && location.search === link.search) return;
      statsLoader.hidden = false;
    });
    window.addEventListener('pageshow', () => { statsLoader.hidden = true; });
  }

  const artwork = '.media-overview-poster, .media-poster > img, [data-video-card] > .aspect-video > img';
  function prepareImages(root) {
    for (const image of root.querySelectorAll(artwork)) {
      if (image.complete || image.matches('.lazyload, .lazyloading, .art-pending')) continue;
      image.classList.add('art-pending');
      const finish = () => {
        image.classList.remove('art-pending');
        image.removeEventListener('load', finish);
        image.removeEventListener('error', finish);
      };
      image.addEventListener('load', finish);
      image.addEventListener('error', finish);
    }
  }
  prepareImages(document);
  document.addEventListener('htmx:load', event => prepareImages(event.detail.elt));

  // A dialog can be reopened before the previous request finishes.
  const pending = new WeakMap();
  document.addEventListener('htmx:beforeRequest', ({detail}) => {
    const {target, xhr, requestConfig} = detail;
    if (requestConfig.verb !== 'get' || !target.matches('[data-modal-content]')) return;
    pending.set(target, xhr);
    target.setAttribute('aria-busy', 'true');
    xhr.addEventListener('loadend', () => {
      if (pending.get(target) !== xhr) return;
      pending.delete(target);
      target.removeAttribute('aria-busy');
      if (xhr.status < 200 || xhr.status >= 400) {
        const error = document.createElement('p');
        error.setAttribute('role', 'alert');
        error.textContent = 'Could not load this dialog. Close it and try again.';
        target.replaceChildren(error);
      }
    }, {once:true});
  });

  // Let the browser decide whether to reuse a speculative document request.
  if (!document.createElement('link').relList.supports('prefetch')) return;
  const desktop = matchMedia('(hover: hover) and (pointer: fine)');
  const hinted = new Set();
  let timer;
  document.addEventListener('pointerover', event => {
    const link = event.target.closest('a[data-media-poster-link]');
    if (!link || event.pointerType !== 'mouse' || !desktop.matches || hinted.size >= 3) return;
    if (link.origin !== location.origin || !link.pathname.includes('/details/') || hinted.has(link.href)) return;
    clearTimeout(timer);
    timer = setTimeout(() => {
      const connection = navigator.connection;
      if (document.hidden || !link.matches(':hover') || connection?.saveData ||
          connection?.effectiveType?.endsWith('2g')) return;
      const hint = document.createElement('link');
      hint.rel = 'prefetch';
      hint.as = 'document';
      hint.href = link.href;
      hinted.add(link.href);
      document.head.append(hint);
    }, 400);
  });
  document.addEventListener('pointerout', () => clearTimeout(timer));
})();
