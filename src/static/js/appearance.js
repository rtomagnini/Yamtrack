// Apply preferences before the first paint, including on direct links to details.
(() => {
  const root = document.documentElement;
  const key = 'yamtrack:' + document.currentScript.dataset.account + ':appearance';
  const defaults = {theme:'dark', accent:'#6551d9', poster:'standard', density:'comfortable', motion:true};
  const chrome = {dark:'#191b21', amoled:'#000000', light:'#ffffff'};
  const meta = document.querySelector('meta[name=theme-color]');

  function read() {
    let saved;
    try { saved = JSON.parse(localStorage.getItem(key)); } catch { return {...defaults}; }
    if (!saved) return {...defaults};
    return {
      theme: typeof saved.theme === 'string' && Object.hasOwn(chrome, saved.theme) ? saved.theme : defaults.theme,
      accent: typeof saved.accent === 'string' && /^#[0-9a-f]{6}$/i.test(saved.accent) ? saved.accent : defaults.accent,
      poster: ['small','large'].includes(saved.poster) ? saved.poster : defaults.poster,
      density: saved.density === 'compact' ? 'compact' : defaults.density,
      motion: saved.motion !== false,
    };
  }

  // Darken bright swatches until white button labels have at least 4.5:1 contrast.
  function buttonColor(hex) {
    let rgb = hex.slice(1).match(/../g).map(pair => parseInt(pair,16));
    while (true) {
      const [r,g,b] = rgb.map(n => n <= 10 ? n/3294.6 : ((n/255 + .055)/1.055)**2.4);
      if (.2126*r + .7152*g + .0722*b <= 1.05/4.5 - .05) return 'rgb(' + rgb.join(' ') + ')';
      rgb = rgb.map(n => Math.floor(n*.94));
    }
  }

  let state = read();
  function apply() {
    const {theme,accent,poster,density,motion} = state;
    Object.assign(root.dataset, {theme,poster,density,motion:motion ? 'auto' : 'off'});
    root.toggleAttribute('data-tinted', accent !== defaults.accent);
    root.style.setProperty('--swatch-color', accent);
    root.style.setProperty('--button-color', buttonColor(accent));
    meta.content = chrome[theme];
    const section = document.getElementById('appearance');
    if (!section) return;
    for (const radio of section.querySelectorAll('input[type=radio]')) {
      radio.checked = state[radio.name] === radio.value;
    }
    section.querySelector('[type=color]').value = accent;
    section.querySelector('[name=motion]').checked = motion;
  }
  apply();

  document.addEventListener('DOMContentLoaded', () => {
    const section = document.getElementById('appearance');
    if (!section) return;
    apply();
    const picker = section.querySelector('[type=color]');
    if (picker.type !== 'color') {
      picker.dataset.hex = '';
      picker.maxLength = 7;
    }
    const status = section.querySelector('[role=status]');
    const message = status.textContent;
    function save() {
      apply();
      try {
        localStorage.setItem(key, JSON.stringify(state));
        status.textContent = message;
      } catch {
        status.textContent = 'Browser storage is unavailable. Changes only apply to this page.';
      }
    }
    section.addEventListener('input', ({target}) => {
      if (target === picker) {
        if (!/^#[0-9a-f]{6}$/i.test(target.value)) {
          status.textContent = 'Enter a hex color such as #6551d9.';
          return;
        }
        state.accent = target.value.toLowerCase();
      } else state[target.name] = target.type === 'checkbox' ? target.checked : target.value;
      save();
    });
    section.querySelector('#appearance-reset').onclick = () => {
      state = {...defaults};
      save();
    };
  });

  function refresh() { state = read(); apply(); }
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) refresh();
  });
  window.addEventListener('pageshow', event => { if (event.persisted) refresh(); });
})();
