(() => {
  const guide = document.getElementById('shortcut-help');
  if (!guide) return;

  const trigger = document.getElementById('shortcut-trigger');
  const enabled = document.getElementById('quick-keys');
  const destinations = {h: guide.dataset.home, s: guide.dataset.statistics, c: guide.dataset.calendar};
  let prefixUntil = 0;
  function reset() { prefixUntil = 0; }

  function updateGuide() {
    reset();
    document.getElementById('quick-key-list').hidden = !enabled.checked;
    if (enabled.checked) trigger.setAttribute('aria-keyshortcuts', '?');
    else trigger.removeAttribute('aria-keyshortcuts');
  }
  enabled.checked = preference('quickKeys', true);
  updateGuide();
  enabled.onchange = () => {
    remember('quickKeys', enabled.checked);
    updateGuide();
  };
  trigger.onclick = () => guide.showModal();
  window.addEventListener('blur', reset);
  window.addEventListener('pageshow', reset);
  document.addEventListener('pointerdown', reset);
  document.addEventListener('focusin', reset);
  document.addEventListener('compositionstart', reset);
  document.addEventListener('keydown', event => {
    const pending = performance.now() < prefixUntil;
    reset();
    if (!enabled.checked || event.defaultPrevented || event.repeat || event.isComposing
        || event.keyCode === 229 || event.altKey || event.ctrlKey || event.metaKey) return;
    if (guide.open && event.key === '?') {
      event.preventDefault();
      guide.close();
      return;
    }
    const target = event.target;
    if (!['?', 'g', 'h', 's', 'c'].includes(event.key) || target.isContentEditable
        || target.closest('input, textarea, select, [role="combobox"], [role="textbox"], [role="listbox"], [role="menu"], .select2-container')
        || shortcutBlocked(event) || document.querySelector('[x-disclosure] [aria-expanded="true"]')) return;
    if (event.key === '?') {
      event.preventDefault();
      guide.showModal();
    } else if (!event.shiftKey && event.key === 'g') {
      prefixUntil = performance.now() + 1500;
    } else if (!event.shiftKey && pending && destinations[event.key]) {
      event.preventDefault();
      location.assign(destinations[event.key]);
    }
  });
})();

// Alpine initializes these directives on both full pages and HTMX fragments.
document.addEventListener('alpine:init', () => {
  Alpine.directive('disclosure', (root, {expression}, {evaluate, cleanup}) => {
    const button = root.querySelector('button');
    function close(restore) {
      if (button.getAttribute('aria-expanded') !== 'true') return;
      evaluate(expression + ' = false');
      if (restore) button.focus({preventScroll:true});
    }
    function onKey(event) {
      if (event.key === 'Escape' && !event.isComposing) close(true);
      // Alpine may still be starting the enter transition on a fast Tab.
      if (event.key === 'Tab' && !event.shiftKey && event.target === button && evaluate(expression)) {
        const first = root.querySelector('.filter-option');
        if (first && !first.getClientRects().length) {
          event.preventDefault();
          Alpine.nextTick(() => {
            if (document.activeElement === button && evaluate(expression)) first.focus();
          });
        }
      }
    }
    function onLeave(event) {
      if (event.relatedTarget && !root.contains(event.relatedTarget)) close(false);
    }
    function onChoice(event) {
      if (event.target.closest('.filter-option, [data-disclosure-choice]')) close(true);
    }
    root.addEventListener('keydown', onKey);
    root.addEventListener('focusout', onLeave);
    root.addEventListener('click', onChoice);
    cleanup(() => {
      root.removeEventListener('keydown', onKey);
      root.removeEventListener('focusout', onLeave);
      root.removeEventListener('click', onChoice);
    });
  });

  Alpine.directive('modal', (panel, {expression}, {effect, evaluate, cleanup}) => {
    panel.tabIndex = -1;
    panel.setAttribute('role', 'dialog');
    let opener;
    function cycle(event) {
      if (event.key !== 'Tab') return;
      const controls = [...panel.querySelectorAll('a[href], button, input, select, textarea, summary, [tabindex]')]
        .filter(el => el.tabIndex >= 0 && !el.matches(':disabled') && el.getClientRects().length);
      const first = controls[0];
      const last = controls.at(-1);
      if (!first || event.target === panel || event.target === (event.shiftKey ? first : last)) {
        event.preventDefault();
        (event.shiftKey ? last : first)?.focus();
      }
    }
    panel.addEventListener('keydown', cycle);
    cleanup(() => panel.removeEventListener('keydown', cycle));
    effect(() => {
      const open = evaluate(expression);
      if (open) {
        opener = document.activeElement;
        panel.setAttribute('aria-modal', 'true');
        Alpine.nextTick(() => requestAnimationFrame(() => {
          if (panel.isConnected && panel.hasAttribute('aria-modal') && !panel.contains(document.activeElement))
            panel.focus({preventScroll:true});
        }));
      } else {
        panel.removeAttribute('aria-modal');
        // Card dialogs restore their own action button after the menu closes.
        const origin = opener;
        opener = null;
        if (origin && !panel.hasAttribute('x-ref')) {
          // Wait for x-show to finish hiding before Enter can reopen the panel.
          Alpine.nextTick(() => {
            if (!panel.hasAttribute('aria-modal') && !document.querySelector('[aria-modal="true"], dialog[open]'))
              origin.focus({preventScroll:true});
          });
        }
      }
    });
  });
});
