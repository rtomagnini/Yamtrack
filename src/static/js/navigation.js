
const rail = document.querySelector('.app-rail');
const railToggle = rail?.querySelector('.rail-toggle');
const accountKey = 'yamtrack:' + document.body.dataset.account + ':';
function preference(key, fallback) {
  try { return JSON.parse(localStorage.getItem(accountKey + key)) ?? fallback; }
  catch { return fallback; }
}
function remember(key, value) {
  try { localStorage.setItem(accountKey + key, JSON.stringify(value)); }
  catch { /* Storage can be disabled. */ }
}

if (railToggle) {
  function collapse(value) {
    rail.classList.toggle('collapsed', value);
    railToggle.title = value ? 'Expand navigation' : 'Collapse navigation';
    railToggle.setAttribute('aria-label', railToggle.title);
  }
  rail.querySelectorAll('a, form button').forEach(link => {
    link.title = link.textContent.trim();
    link.setAttribute('aria-label', link.title);
  });
  collapse(preference('collapsed', false));
  railToggle.onclick = () => {
    collapse(!rail.classList.contains('collapsed'));
    remember('collapsed', rail.classList.contains('collapsed'));
  };
}

const searchForm = document.querySelector('.app-header-search');
if (searchForm) {
  const input = searchForm.elements.q;
  const type = searchForm.elements.media_type;
  const popup = document.querySelector('#search-suggestions');
  const recent = () => preference('search:' + type.value, []);
  let timer;
  let controller;

  function closeSearch() {
    clearTimeout(timer);
    controller?.abort();
    popup.hidden = true;
  }
  function showSuggestions() {
    closeSearch();
    popup.replaceChildren();
    const term = input.value.trim();
    if (!term) {
      recent().forEach(query => {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = query;
        button.onclick = () => { input.value = query; searchForm.requestSubmit(); };
        popup.append(button);
      });
      if (popup.childElementCount) {
        const clear = document.createElement('button');
        clear.type = 'button';
        clear.textContent = 'Clear recent searches';
        clear.onclick = () => { remember('search:' + type.value, []); closeSearch(); };
        popup.append(clear);
        popup.hidden = false;
      }
    } else if (term.length >= 2) {
      timer = setTimeout(async () => {
        controller = new AbortController();
        const params = new URLSearchParams({q: term, media_type: type.value});
        try {
          const response = await fetch(searchForm.dataset.suggestions + '?' + params, {signal: controller.signal});
          if (!response.ok) return;
          const {results} = await response.json();
          for (const result of results) {
            const link = document.createElement('a');
            link.href = result.url;
            if (result.image) {
              const image = new Image();
              image.alt = '';
              image.src = result.image;
              link.append(image);
            }
            link.append(result.title);
            popup.append(link);
          }
          popup.hidden = !results.length;
        } catch { /* The full search form still works offline. */ }
      }, 240);
    }
  }
  searchForm.addEventListener('submit', () => {
    const term = input.value.trim();
    if (term) remember('search:' + type.value, [term, ...recent().filter(q => q !== term)].slice(0, 5));
  });
  input.addEventListener('input', showSuggestions);
  input.addEventListener('focus', event => {
    if (!popup.contains(event.relatedTarget)) showSuggestions();
  });
  // Keep the search open on touch browsers where buttons do not receive focus.
  popup.addEventListener('mousedown', event => event.preventDefault());
  type.addEventListener('change', closeSearch);
  document.addEventListener('pointerdown', event => { if (!searchForm.contains(event.target)) closeSearch(); });
  searchForm.addEventListener('focusout', event => { if (!searchForm.contains(event.relatedTarget)) closeSearch(); });
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      input.focus();
      input.select();
    }
    if (event.key === 'Escape' && searchForm.contains(event.target)) {
      closeSearch();
      document.activeElement.blur();
    }
    if (!popup.hidden && ['ArrowDown', 'ArrowUp'].includes(event.key)
        && (event.target === input || popup.contains(event.target))) {
      event.preventDefault();
      const options = [input, ...popup.children];
      const delta = event.key === 'ArrowDown' ? 1 : -1;
      options[(options.indexOf(event.target) + delta + options.length) % options.length].focus();
    }
  });
}

const overview = document.querySelector('.media-overview:not(.media-overview-game)');
if (overview?.querySelector('.media-overview-description')) {
  const description = overview.querySelector('.media-overview-description');
  const mobile = matchMedia('(max-width: 47.99rem)');
  function positionDescription() {
    description.classList.toggle('mobile-description', mobile.matches);
    if (mobile.matches) overview.after(description);
    else overview.append(description);
  }
  mobile.addEventListener('change', positionDescription);
  positionDescription();
}

const calendarGrid = document.querySelector('#month-grid');
const mobileAgenda = document.querySelector('#mobile-agenda');
if (mobileAgenda && matchMedia('(max-width: 47.99rem)').matches) {
  calendarGrid.replaceWith(mobileAgenda.content);
  document.querySelector('.calendar-shell [aria-label="Grid view"]').removeAttribute('aria-current');
  document.querySelector('.calendar-shell [aria-label="List view"]').setAttribute('aria-current','true');
  document.querySelectorAll('.calendar-shell a[href*="view=grid"]:not([aria-label="Grid view"])').forEach(link => {
    const url = new URL(link.href);
    url.searchParams.delete('view');
    link.href = url.href;
  });
  if (location.hash === '#calendar-today') document.getElementById('calendar-today')?.scrollIntoView();
} else if (calendarGrid) {
  const panel = calendarGrid.querySelector('dialog');
  calendarGrid.addEventListener('click', event => {
    const cell = event.target.closest('.calendar-cell');
    if (!cell || event.target.closest('a')) return;
    panel.querySelector('h2').textContent = cell.querySelector('button').dataset.date;
    const entries = cell.querySelectorAll('a');
    panel.querySelector('div').replaceChildren(...Array.from(entries, el => el.cloneNode(true)));
    if (!entries.length) panel.querySelector('div').textContent = 'No releases scheduled.';
    panel.showModal();
  });
}

const libraryGrid = document.querySelector('main:has(.library-toolbar) .media-grid, .search-results');
if (libraryGrid) {
  const density = document.createElement('button');
  density.type = 'button';
  density.className = 'filter-control density-toggle';
  density.textContent = 'Compact';
  function setDensity(compact) {
    density.setAttribute('aria-pressed', String(compact));
    libraryGrid.classList.toggle('compact-grid', compact);
  }
  setDensity(preference('compactGrid', false));
  density.onclick = () => {
    const compact = !libraryGrid.classList.contains('compact-grid');
    remember('compactGrid', compact);
    setDensity(compact);
  };
  document.querySelector('main .filter-layout')?.before(density);
}

const settingsNav = document.querySelector('.settings-nav');
if (settingsNav) {
  const selector = document.createElement('select');
  selector.className = 'settings-selector theme-field';
  selector.setAttribute('aria-label', 'Settings section');
  for (const link of settingsNav.querySelectorAll('a')) {
    selector.add(new Option(link.textContent.trim(), link.href, false, location.pathname === link.pathname));
  }
  selector.onchange = () => location.assign(selector.value);
  settingsNav.before(selector);
}
function imageFallback(img) {
  if (!(img instanceof HTMLImageElement) || !img.closest('main') || img.classList.contains('lazyload')) return;
  if (img.matches('.detail-backdrop')) {
    img.remove();
    return;
  }
  const fallback = document.body.dataset.fallback;
  if (fallback && img.getAttribute('src') !== fallback) {
    img.removeAttribute('srcset');
    img.src = fallback;
    img.classList.add('artwork-unavailable');
  }
}
document.addEventListener('error', event => imageFallback(event.target), true);
for (const img of document.querySelectorAll('main img[src]')) {
  if (img.complete && !img.naturalWidth) imageFallback(img);
}

window.offerWatchUndo = (token, refresh) => {
  document.querySelector('.undo-watch')?.remove();
  if (!token) return;
  const toast = document.createElement('div');
  toast.className = 'undo-watch theme-raised';
  toast.setAttribute('role', 'status');
  const undo = document.createElement('button');
  undo.type = 'button';
  undo.textContent = 'Undo';
  toast.append('Marked watched', undo);
  document.body.append(toast);
  const timeout = setTimeout(() => toast.remove(), 10000);
  undo.onclick = async () => {
    clearTimeout(timeout);
    undo.disabled = true;
    try {
      const csrfmiddlewaretoken = document.querySelector('[name=csrfmiddlewaretoken]').value;
      const response = await fetch(document.body.dataset.undo, {
        method: 'POST', body: new URLSearchParams({token, csrfmiddlewaretoken})
      });
      if (response.status !== 204) throw new Error();
    } catch {
      toast.textContent = 'Could not undo. Check your history.';
      setTimeout(() => toast.remove(), 5000);
      return;
    }
    toast.remove();
    try {
      if (!refresh || await refresh() === false) location.reload();
    } catch {
      // Undo succeeded. Reload if we could not update the current view in place.
      location.reload();
    }
  };
};
document.addEventListener('htmx:afterRequest', event => {
  if (!event.detail.successful) return;
  const token = event.detail.xhr.getResponseHeader('X-Undo-Watch');
  if (!token) return;
  const filters = document.getElementById('youtube-filter-form');
  window.offerWatchUndo(token, filters && (() => filters.requestSubmit()));
});

// Keep native back/forward caching and restore the visible item if the page was rebuilt.
if (document.querySelector('.episode-stream, .library-toolbar, [data-video-card], #home-feed')) {
  const anchors = '[data-episode-card][id], [data-video-card][id], .media-action-card .media-poster a[href]';
  window.addEventListener('pagehide', () => {
    const row = Array.from(document.querySelectorAll(anchors)).find(el => el.getBoundingClientRect().bottom > 90);
    if (!row) return;
    const visibleItem = { key: row.id || row.href, offset: row.getBoundingClientRect().top };
    history.replaceState({...history.state, visibleItem}, '');
  });
  window.addEventListener('pageshow', event => {
    const item = history.state?.visibleItem;
    if (event.persisted || !item || performance.getEntriesByType('navigation')[0]?.type !== 'back_forward') return;
    const row = Array.from(document.querySelectorAll(anchors)).find(el => (el.id || el.href) === item.key);
    if (row) requestAnimationFrame(() => window.scrollBy(0, row.getBoundingClientRect().top - item.offset));
  });
}

const mobileNav = document.querySelector('.mobile-nav');
if (mobileNav) {
  const smallScreen = matchMedia('(max-width: 63.99rem)');
  let lastY = 0;
  function updateNavigation() {
    if (!smallScreen.matches) return;
    const y = Math.max(0, window.scrollY);
    const atBottom = y + window.innerHeight >= document.documentElement.scrollHeight - 2;
    if (y > 70 && !atBottom && Math.abs(y - lastY) < 14) return;
    mobileNav.classList.toggle('nav-hidden', y > 70 && !atBottom && y > lastY);
    lastY = y;
  }
  window.addEventListener('scroll', updateNavigation, {passive:true});
  window.addEventListener('pageshow', () => {
    lastY = window.scrollY;
    mobileNav.classList.remove('nav-hidden');
  });
}
