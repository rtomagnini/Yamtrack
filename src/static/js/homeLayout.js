(() => {
  const home = document.getElementById('home-browsing');
  const dialog = document.getElementById('home-settings');
  const list = document.getElementById('home-order');
  const hiddenList = document.getElementById('home-hidden');
  const manage = document.getElementById('manage-home');
  let order = preference('sectionOrder', []);
  let hidden = preference('hiddenCards', {});
  let expiry;
  const original = new Map();
  const sections = () => [...home.querySelectorAll('[data-home-section]')];

  function applyLayout() {
    clearTimeout(expiry);
    const now = Date.now();
    for (const [key, entry] of Object.entries(hidden)) {
      if (entry.until <= now) delete hidden[key];
    }
    const deadlines = Object.values(hidden).map(entry => entry.until);
    if (deadlines.length) expiry = setTimeout(applyLayout, Math.min(...deadlines) - now + 50);
    manage.classList.toggle('has-hidden', Boolean(deadlines.length));
    const container = document.getElementById('home-sections');
    const rows = sections();
    for (const section of rows) {
      const key = section.dataset.homeSection;
      if (!original.has(key)) original.set(key, original.size);
      const cards = section.querySelectorAll('[data-home-item]');
      for (const card of cards) card.hidden = Boolean(hidden[card.dataset.homeItem]);
      section.querySelector('.hidden-summary').hidden = !cards.length || [...cards].some(card => !card.hidden);
    }
    const allHidden = rows.length > 0 && !container.querySelector('[data-home-item]:not([hidden]), [data-home-load-more]');
    container.hidden = allHidden;
    document.getElementById('home-hidden-state').hidden = !allHidden;
    const rank = section => {
      const index = order.indexOf(section.dataset.homeSection);
      return index < 0 ? order.length + original.get(section.dataset.homeSection) : index;
    };
    rows.sort((a,b) => rank(a) - rank(b)).forEach((section, index) => {
      if (section !== container.children[index]) container.insertBefore(section, container.children[index]);
    });
    if (dialog.open) renderHidden();
  }

  function button(label, content, action) {
    const control = document.createElement('button');
    control.type = 'button';
    control.className = 'filter-control';
    control.setAttribute('aria-label', label);
    control.textContent = content;
    control.onclick = action;
    return control;
  }

  function renderHidden() {
    hiddenList.replaceChildren();
    for (const [key, entry] of Object.entries(hidden)) {
      const row = document.createElement('li');
      const name = document.createElement('span');
      name.textContent = entry.title;
      row.append(name, button('Restore ' + entry.title, 'Restore', () => {
        delete hidden[key];
        remember('hiddenCards', hidden);
        applyLayout();
        (hiddenList.querySelector('button') || dialog.querySelector('button')).focus();
      }));
      hiddenList.append(row);
    }
    hiddenList.parentElement.hidden = !hiddenList.children.length;
  }

  function saveOrder() {
    const current = [...list.children].map(row => row.dataset.key);
    order = [...current, ...order.filter(key => !current.includes(key))];
    remember('sectionOrder', order);
    applyLayout();
  }

  function renderOrder() {
    list.replaceChildren();
    for (const section of sections()) {
      const row = document.createElement('li');
      row.dataset.key = section.dataset.homeSection;
      const label = section.querySelector('[data-section-name]').textContent;
      const grip = document.createElement('span');
      grip.textContent = label;
      grip.onpointerdown = event => {
        if (!event.isPrimary || event.button !== 0) return;
        list.setPointerCapture(event.pointerId);
        row.classList.add('dragging');
        list.onpointermove = move => {
          const target = document.elementFromPoint(move.clientX, move.clientY)?.closest('#home-order li');
          if (!target || target === row) return;
          const bounds = target.getBoundingClientRect();
          const middle = bounds.top + bounds.height / 2;
          const below = row.compareDocumentPosition(target) & Node.DOCUMENT_POSITION_FOLLOWING;
          if (below && move.clientY > middle) target.after(row);
          if (!below && move.clientY < middle) target.before(row);
        };
        list.onlostpointercapture = () => {
          list.onpointermove = null;
          row.classList.remove('dragging');
          saveOrder();
        };
      };
      const up = button('Move ' + label + ' up', '\u2191', () => {
        if (row.previousElementSibling) row.after(row.previousElementSibling);
        saveOrder();
        up.focus();
      });
      const down = button('Move ' + label + ' down', '\u2193', () => {
        if (row.nextElementSibling) row.before(row.nextElementSibling);
        saveOrder();
        down.focus();
      });
      row.append(grip, up, down);
      list.append(row);
    }
  }

  manage.onclick = () => {
    renderOrder();
    renderHidden();
    dialog.showModal();
  };
  document.getElementById('reset-home').onclick = () => {
    order = [];
    remember('sectionOrder', order);
    applyLayout();
    renderOrder();
  };
  home.addEventListener('click', event => {
    if (event.target.closest('.hidden-summary')) return manage.click();
    const card = event.target.closest('[data-hide-card]')?.closest('[data-home-item]');
    if (!card) return;
    hidden[card.dataset.homeItem] = {
      title: card.querySelector('a[title]').title,
      until: Date.now() + 86400000
    };
    remember('hiddenCards', hidden);
    applyLayout();
    manage.focus({preventScroll:true});
  });
  document.addEventListener('htmx:afterSwap', applyLayout);
  window.addEventListener('pageshow', applyLayout);
  applyLayout();
})();
