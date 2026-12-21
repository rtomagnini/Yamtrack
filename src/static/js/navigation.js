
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
  const compact = () => rail.classList.contains('collapsed') && matchMedia('(min-width:64rem)').matches;
  for (const label of rail.querySelectorAll('.rail-group')) {
    const name = label.textContent.trim();
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = name;
    label.replaceChildren(button);
    const items = [];
    for (let item = label.nextElementSibling; item && !item.matches('.rail-group'); item = item.nextElementSibling) {
      items.push(item);
    }
    const key = 'railGroup:' + name;
    function setExpanded(expanded) {
      button.setAttribute('aria-expanded', String(expanded));
      items.forEach(item => item.classList.toggle('rail-folded', !expanded));
    }
    if (items.some(item => item.querySelector('.theme-selected'))) label.classList.add('has-current');
    setExpanded(preference(key, true));
    button.onclick = () => {
      const expanded = button.getAttribute('aria-expanded') !== 'true';
      setExpanded(expanded);
      remember(key, expanded);
    };
  }

  const tip = document.createElement('div');
  tip.className = 'rail-tooltip';
  tip.setAttribute('aria-hidden', 'true');
  tip.hidden = true;
  document.body.append(tip);
  const hideTip = () => { tip.hidden = true; };
  for (const link of rail.querySelectorAll('nav a, .rail-more')) {
    const name = link.getAttribute('aria-label') || link.textContent.trim();
    link.setAttribute('aria-label', name);
    if (link.matches('.theme-selected')) link.setAttribute('aria-current', 'page');
    function showTip() {
      if (!compact() || link.getAttribute('aria-expanded') === 'true') return;
      const rect = link.getBoundingClientRect();
      tip.textContent = name;
      tip.style.top = (rect.top + rect.height / 2) + 'px';
      tip.style.left = (rail.getBoundingClientRect().right + 8) + 'px';
      tip.hidden = false;
    }
    link.addEventListener('pointerenter', event => { if (event.pointerType === 'mouse') showTip(); });
    link.addEventListener('focus', showTip);
    for (const event of ['pointerleave', 'blur', 'click']) link.addEventListener(event, hideTip);
  }
  rail.querySelector('nav').addEventListener('scroll', hideTip);
  rail.addEventListener('keydown', event => { if (event.key === 'Escape') hideTip(); });
  window.addEventListener('resize', hideTip);
  collapse(preference('collapsed', false));
  railToggle.onclick = () => {
    collapse(!rail.classList.contains('collapsed'));
    remember('collapsed', rail.classList.contains('collapsed'));
  };
}

function shortcutBlocked(event) {
  return event.defaultPrevented || event.isComposing || event.keyCode === 229
    || document.querySelector('dialog[open], [aria-modal="true"]:not([hidden]), .app-workspace[inert], .select2-container--open');
}

const searchForm = document.querySelector('.app-header-search');
if (searchForm) {
  const input = searchForm.elements.q;
  const type = searchForm.elements.media_type;
  const popup = document.querySelector('#search-suggestions');
  const historyKey = 'librarySearches';
  const recent = () => {
    const saved = preference(historyKey, null) ?? preference('search:' + type.value, []);
    return Array.isArray(saved) ? saved.filter(q => typeof q === 'string').slice(0, 5) : [];
  };
  let timer;
  let controller;

  function record(term) {
    if (term) remember(historyKey, [term, ...recent().filter(q => q !== term)].slice(0, 5));
  }
  function closeSearch() {
    clearTimeout(timer);
    controller?.abort();
    popup.hidden = true;
  }
  function append(tag, text, parent = popup) {
    const element = document.createElement(tag);
    element.textContent = text;
    parent.append(element);
    return element;
  }
  function button(text, action) {
    const control = append('button', text);
    control.type = 'button';
    control.onclick = action;
    return control;
  }
  function renderResults(results, term, failed = false) {
    popup.replaceChildren();
    const label = failed ? 'Library search unavailable' : results.length ? 'Your library' : 'No matches in your library';
    append('p', label).setAttribute('role', 'status');
    for (const result of results) {
      const link = append('a', '');
      link.href = result.url;
      link.dataset.kind = result.type;
      link.onclick = () => record(term);
      const image = new Image();
      image.alt = '';
      image.addEventListener('error', () => { image.src = document.body.dataset.fallback; }, {once:true});
      image.src = result.image || document.body.dataset.fallback;
      link.append(image);
      const body = append('span', '', link);
      append('strong', result.title, body);
      append('small', result.category + ' \u00b7 ' + result.progress, body);
    }
    const category = type.selectedOptions[0]?.textContent.trim() || 'catalog';
    button('Search ' + category + ' \u2192', () => searchForm.requestSubmit());
    popup.hidden = false;
    popup.scrollTop = 0;
  }
  function showSuggestions() {
    closeSearch();
    popup.replaceChildren();
    const term = input.value.trim();
    if (!term) {
      const searches = recent();
      if (!searches.length) return;
      append('p', 'Recent searches');
      for (const query of searches) {
        button(query, () => {
          input.value = query;
          input.focus();
          showSuggestions();
        });
      }
      button('Clear recent searches', () => {
        remember(historyKey, []);
        closeSearch();
        input.focus();
      });
      popup.hidden = false;
    } else if (term.length >= 2) {
      timer = setTimeout(async () => {
        controller = new AbortController();
        const {signal} = controller;
        const params = new URLSearchParams({q:term, media_type:'all'});
        try {
          const response = await fetch(searchForm.dataset.suggestions + '?' + params, {signal});
          if (!response.ok) throw new Error();
          const {results} = await response.json();
          if (!signal.aborted) renderResults(results, term);
        } catch {
          if (!signal.aborted) renderResults([], term, true);
        }
      }, 200);
    }
  }
  searchForm.addEventListener('submit', () => {
    record(input.value.trim());
    closeSearch();
  });
  input.addEventListener('input', showSuggestions);
  input.addEventListener('focus', event => {
    if (!popup.contains(event.relatedTarget)) showSuggestions();
  });
  // Keep the search open on touch browsers where buttons do not receive focus.
  popup.addEventListener('mousedown', event => event.preventDefault());
  type.addEventListener('change', () => {
    closeSearch();
    if (input.value.trim()) input.focus();
  });
  document.addEventListener('pointerdown', event => { if (!searchForm.contains(event.target)) closeSearch(); });
  searchForm.addEventListener('focusout', event => { if (!searchForm.contains(event.relatedTarget)) closeSearch(); });
  document.addEventListener('keydown', event => {
    if (!['k', 'K', 'Escape', 'ArrowDown', 'ArrowUp'].includes(event.key) || shortcutBlocked(event)) return;
    if (!event.altKey && !event.shiftKey && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      input.focus();
      input.select();
    }
    if (event.key === 'Escape' && searchForm.contains(event.target)) {
      event.preventDefault();
      if (popup.contains(event.target)) input.focus();
      else if (popup.hidden) input.blur();
      closeSearch();
    }
    if (!popup.hidden && ['ArrowDown', 'ArrowUp'].includes(event.key)
        && (event.target === input || popup.contains(event.target))) {
      event.preventDefault();
      const options = [input, ...popup.querySelectorAll('a,button')];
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

// Resolve the target after the mobile agenda has replaced the month grid.
const calendarToday = document.getElementById('calendar-today');
if (calendarToday) {
  const params = new URLSearchParams(location.search);
  const defaultMonth = !params.has('month') && !params.has('year');
  const restoring = performance.getEntriesByType('navigation')[0]?.type === 'back_forward';
  if (!restoring && (location.hash === '#calendar-today' || (!location.hash && defaultMonth))) {
    calendarToday.scrollIntoView({ block: 'start' });
  }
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
  if (img.matches('.detail-backdrop, .poster-light img')) {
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

document.addEventListener('click', event => {
  const button = event.target.closest('[data-empty-target]');
  if (button) document.getElementById(button.dataset.emptyTarget)?.click();
});
