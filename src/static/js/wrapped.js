(() => {
  const lime = '#d3ff72';
  const white = '#fffaff';
  const pale = '#e0d5ff';

  // Only draw images that can safely be exported by the browser.
  function cover(url) {
    if (!/^(https?:\/\/|\/(?!\/))/i.test(url)) return Promise.resolve(null);
    return new Promise(resolve => {
      const image = new Image();
      const timer = setTimeout(() => {
        image.onload = image.onerror = null;
        image.removeAttribute('src');
        resolve(null);
      }, 3500);
      image.crossOrigin = 'anonymous';
      image.referrerPolicy = 'no-referrer';
      image.onload = image.onerror = () => {
        clearTimeout(timer);
        resolve(image.naturalWidth ? image : null);
      };
      image.src = url;
    });
  }

  async function makeCard(data, draw) {
    const canvas = document.createElement('canvas');
    canvas.width = 1080;
    canvas.height = 1920;
    const ctx = canvas.getContext('2d');
    const images = await Promise.all(data.favorites.map(row => cover(row.image)));
    function text(value, x, y, size, color = white, width = 930, weight = 800, fit = false) {
      ctx.font = weight + ' ' + size + 'px Inter, Arial, sans-serif';
      ctx.fillStyle = color;
      let label = String(value);
      if (fit) {
        const fitted = Math.min(size, size * width / ctx.measureText(label).width);
        ctx.font = weight + ' ' + fitted + 'px Inter, Arial, sans-serif';
      } else if (ctx.measureText(label).width > width) {
        const chars = Array.from(label);
        while (chars.length && ctx.measureText(chars.join('') + '…').width > width) chars.pop();
        label = chars.join('').trimEnd() + '…';
      }
      ctx.fillText(label, x, y);
    }
    function panel(x, y, w, h, radius, color) {
      ctx.beginPath();
      ctx.roundRect(x, y, w, h, radius);
      ctx.fillStyle = color;
      ctx.fill();
    }
    draw({ctx, text, panel}, data, images);
    return new Promise((resolve, reject) => canvas.toBlob(
      blob => blob ? resolve(blob) : reject(new Error('PNG unavailable')), 'image/png'
    ));
  }

  function drawMusic({ctx, text, panel}, data, images) {
    const mint = '#a0ffcf';
    const peach = '#ffc198';
    const bg = ctx.createLinearGradient(0, 0, 960, 1920);
    bg.addColorStop(0, '#104f52');
    bg.addColorStop(.45, '#18132e');
    bg.addColorStop(1, '#4d205f');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, 1080, 1920);

    // Grooves and spindle of the record, cropped at the top right.
    ctx.save();
    ctx.translate(948, 175);
    for (let r = 394; r > 112; r -= 10) {
      ctx.beginPath();
      ctx.arc(0, 0, r, 0, 2 * Math.PI);
      ctx.strokeStyle = r === 394 ? mint : '#b4ffed50';
      ctx.lineWidth = r === 394 ? 6 : 2;
      ctx.stroke();
    }
    panel(-112, -112, 224, 224, 112, mint);
    panel(-18, -18, 36, 36, 18, '#15192c');
    ctx.restore();

    text('Yamtrack', 70, 127, 52);
    text('M U S I C   /   W R A P P E D', 72, 196, 29, mint);
    text(data.year, 56, 434, 190, white, 545);
    text('Listening time', 72, 598, 46, pale, 930, 600);
    text(data.time, 62, 740, 128, mint, 945, 800, true);
    const stats = [[data.plays, 'Plays'], [data.tracks, 'Tracks'], [data.sessions, 'Sessions']];
    stats.forEach(([value, label], i) => {
      const x = 68 + i * 320;
      panel(x, 808, 304, 178, 36, '#ffffff12');
      text(value || '–', x + 28, 890, 62, white, 248);
      text(label, x + 30, 950, 34, pale, 248, 600);
    });

    data.favorites.forEach((row, i) => {
      const y = 1060 + i * 262;
      const accent = i ? mint : peach;
      const radius = i ? 38 : 105;
      ctx.save();
      panel(70, y, 210, 210, radius, accent);
      ctx.clip();
      const image = images[i];
      if (image) {
        const size = Math.min(image.naturalWidth, image.naturalHeight);
        ctx.drawImage(image, (image.naturalWidth - size) / 2, (image.naturalHeight - size) / 2,
          size, size, 70, y, 210, 210);
      } else {
        ctx.textAlign = 'center';
        text(i ? '♫' : Array.from(row.title)[0] || '★', 175, y + 145, 112, '#201731', 175);
      }
      ctx.restore();
      text(row.label, 320, y + 49, 37, accent, 690, 650);
      text(row.title || '–', 318, y + 126, 62, white, 690);
      text(row.value, 320, y + 187, 36, pale, 690, 550);
    });
    panel(70, 1600, 940, 3, 1, '#ffffff40');
    text(data.profile || 'My year in music', 70, 1720, 68, peach);
    text(data.streak ? data.streak + '-day listening streak' : 'Yamtrack Wrapped · ' + data.year,
      72, 1800, 43, white, 930, 600);
  }

  function musicData(el) {
    const d = el.dataset;
    return {
      ...d,
      favorites: [
        {label: 'Artist of the year', title: d.artist, value: d.artistTime, image: d.portrait},
        {label: 'Track of the year', title: d.track, value: d.credit, image: d.cover},
      ],
    };
  }

  function drawSummary({ctx, text, panel}, data, images) {
    const bg = ctx.createLinearGradient(0, 0, 420, 1920);
    bg.addColorStop(0, '#301774');
    bg.addColorStop(.24, '#632bd4');
    bg.addColorStop(.5, '#251847');
    bg.addColorStop(.8, '#18132d');
    bg.addColorStop(1, '#323064');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, 1080, 1920);

    // A fan of tilted rings echoes the opening slide.
    ctx.save();
    ctx.translate(922, 214);
    ctx.rotate(.55);
    for (let i = 0; i < 16; i++) {
      ctx.beginPath();
      ctx.ellipse(0, 0, 80 + i * 17, 162 + i * 22, 0, 0, Math.PI * 2);
      ctx.strokeStyle = i === 6 ? '#b1ffed' : '#cbb4ff77';
      ctx.lineWidth = i === 6 ? 9 : 3;
      ctx.stroke();
    }
    ctx.restore();
    function spark(x, y, radius, color) {
      ctx.beginPath();
      ctx.moveTo(x, y - radius);
      ctx.quadraticCurveTo(x, y, x + radius, y);
      ctx.quadraticCurveTo(x, y, x, y + radius);
      ctx.quadraticCurveTo(x, y, x - radius, y);
      ctx.quadraticCurveTo(x, y, x, y - radius);
      ctx.fillStyle = color;
      ctx.fill();
    }
    spark(902, 229, 107, lime);
    spark(770, 120, 35, white);
    spark(1002, 336, 46, '#ffb9cf');
    text('Yamtrack', 70, 134, 58);
    text('W R A P P E D', 72, 196, 33, pale);
    text(data.year, 54, 437, 264, lime, 692, 900, true);

    panel(48, 504, 984, 412, 56, '#100b2bc9');
    const total = data.total || data.activities.toLocaleString('en');
    text(data.total ? 'COMBINED TIME' : 'ACTIVITIES LOGGED', 88, 578, 31, pale);
    text(total, 80, 700, 126, white, 910, 850, true);
    let left = 88;
    for (const slice of data.slices) {
      const width = 904 * slice.share / 100;
      if (width > 3) panel(left, 738, width - 3, 14, 7, slice.color);
      left += width;
    }
    if (!data.slices.length) panel(88, 738, 904, 5, 2, '#ffffff40');
    const stats = [[data.days, 'Active days'], [data.streak, 'Day streak']];
    if (data.total) stats.push([data.activities, 'Activities']);
    stats.forEach(([value, name], i) => {
      const x = 88 + i * 930 / stats.length;
      text(value.toLocaleString('en'), x, 832, 62, lime, 280, 800, true);
      text(name, x, 880, 33, pale, 280, 600);
    });

    const rows = data.favorites;
    const step = 688 / Math.max(1, rows.length);
    rows.forEach((row, i) => {
      const y = 948 + i * step;
      const size = Math.min(196, step - 38);
      const round = row.kind === 'music' || row.kind === 'youtube';
      const w = round ? size : size * .72;
      const mid = y + (step - 14) / 2;
      const x = 80 + Math.min(size, 170) / 2;
      const accent = row.color;
      panel(50, y, 980, step - 14, 34, accent + '17');
      ctx.save();
      panel(x - w / 2, mid - size / 2, w, size, round ? size / 2 : 16, accent);
      ctx.clip();
      const image = images[i];
      if (image) {
        const scale = Math.max(w / image.naturalWidth, size / image.naturalHeight);
        const iw = image.naturalWidth * scale, ih = image.naturalHeight * scale;
        ctx.drawImage(image, x - iw / 2, mid - ih / 2, iw, ih);
      } else {
        ctx.textAlign = 'center';
        text(Array.from(row.title)[0].toUpperCase(), x, mid + 24, 72, '#18132d', w - 8);
      }
      ctx.restore();
      const tx = x + w / 2 + 32;
      const titleWidth = 990 - tx;
      ctx.font = '800 50px Inter, Arial, sans-serif';
      const wrap = ctx.measureText(row.title).width > titleWidth;
      const labelY = mid - (wrap ? 39 : 19);
      ctx.textAlign = 'right';
      text(row.value, 991, labelY, 31, pale, 320, 650);
      ctx.textAlign = 'left';
      text(row.label.toUpperCase(), tx, labelY, 29, accent, 650 - tx, 750, true);
      if (wrap) {
        ctx.font = '800 40px Inter, Arial, sans-serif';
        const words = row.title.split(/\s+/);
        let line = words.shift();
        while (words.length && ctx.measureText(line + ' ' + words[0]).width <= titleWidth) {
          line += ' ' + words.shift();
        }
        text(line, tx, mid + (words.length ? 9 : 26), 40, white, titleWidth);
        if (words.length) text(words.join(' '), tx, mid + 55, 40, white, titleWidth);
      } else {
        text(row.title, tx, mid + 45, 50, white, titleWidth);
      }
    });
    if (!rows.length) {
      spark(540, 1260, 190, lime);
      spark(748, 1096, 62, pale);
      spark(326, 1380, 44, '#ffb9cf');
    }
    spark(105, 1733, 44, lime);
    text(data.profile || 'My year in media', 173, 1749, 68, lime, 835);
    const footer = data.marathon ? data.episodes + ' in a row · ' + data.marathon
      : data.peak ? 'Peak month · ' + data.peak : 'Yamtrack Wrapped · ' + data.year;
    text(footer, 176, 1813, 36, white, 826, 600);
  }

  document.addEventListener('alpine:init', () => Alpine.data('wrappedCard', () => ({
    observer: null, disposed: false,
    cardUrl: '', canShare: false, file: null, preparing: false, message: '',
    init() {
      if (!window.IntersectionObserver) return this.prepare();
      this.observer = new IntersectionObserver(entries => {
        if (entries.some(entry => entry.isIntersecting)) {
          this.observer.disconnect();
          this.prepare();
        }
      });
      this.observer.observe(this.$el);
    },
    destroy() {
      this.observer?.disconnect();
      this.disposed = true;
      if (this.cardUrl) URL.revokeObjectURL(this.cardUrl);
    },
    async prepare() {
      if (this.preparing || this.cardUrl) return;
      this.preparing = true;
      this.message = 'Preparing your card…';
      try {
        const music = this.$el.hasAttribute('data-music-card');
        const data = music ? musicData(this.$el) : JSON.parse(document.getElementById('wrapped-card-data').textContent);
        const blob = await makeCard(data, music ? drawMusic : drawSummary);
        if (this.disposed) return;
        this.cardUrl = URL.createObjectURL(blob);
        this.message = 'PNG · 1080 × 1920';
        if (navigator.canShare && navigator.share) {
          this.file = new File([blob], this.$el.querySelector('[download]').download, {type: 'image/png'});
          this.canShare = navigator.canShare({files: [this.file]});
        }
      } catch {
        if (!this.cardUrl) this.message = 'Could not create your card. Try again.';
      } finally {
        this.preparing = false;
      }
    },
    async share() {
      try {
        await navigator.share({files: [this.file]});
      } catch (error) {
        if (error.name !== 'AbortError') this.message = 'Sharing is unavailable. Download the PNG instead.';
      }
    }
  })));

  document.addEventListener('alpine:init', () => Alpine.data('wrappedAtlas', () => {
    const countries = JSON.parse(document.getElementById('wrapped-countries').textContent);
    const names = type => {
      const labels = Intl.DisplayNames && new Intl.DisplayNames('en', {type});
      return code => {
        try { return labels?.of(code) || code; } catch { return code; }
      };
    };
    return {
      selected: countries[0]?.code,
      region: names('region'), language: names('language'),
      get share() { return countries.find(row => row.code === this.selected)?.share; },
      init() {
        const svg = this.$refs.world;
        if (!svg) return;
        const load = async () => {
          try {
            const response = await fetch(this.$el.dataset.map);
            if (!response.ok) throw new Error();
            this.draw(svg, await response.json());
          } catch { svg.hidden = true; svg.style.display = 'none'; }
        };
        if (!window.IntersectionObserver) return load();
        this.observer = new IntersectionObserver(entries => {
          if (entries.some(entry => entry.isIntersecting)) {
            this.observer.disconnect();
            load();
          }
        });
        this.observer.observe(svg);
      },
      destroy() { this.observer?.disconnect(); },
      draw(svg, world) {
        const add = (tag, attrs, code) => {
          const element = document.createElementNS(svg.namespaceURI, tag);
          for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
          if (code) {
            element.dataset.country = code;
            element.addEventListener('click', () => { this.selected = code; });
          }
          svg.append(element);
        };
        const codes = new Set(countries.map(row => row.code));
        for (const [code, [, , d]] of Object.entries(world)) {
          if (d) add('path', {d}, codes.has(code) ? code : null);
        }
        for (const {code, share} of countries) {
          if (!world[code]) continue;
          const [cx, cy] = world[code];
          add('circle', {cx, cy, r: 6 + Math.sqrt(share) * 2}, code);
        }
        const highlight = code => {
          svg.querySelectorAll('[data-country]').forEach(node =>
            node.classList.toggle('selected', node.dataset.country === code));
        };
        highlight(this.selected);
        this.$watch('selected', highlight);
      }
    };
  }));

  document.addEventListener('alpine:init', () => Alpine.data('wrappedMonths', () => {
    const chart = JSON.parse(document.getElementById('wrapped-months').textContent);
    return {
      mode: chart.time ? 'time' : 'activities',
      chosen: null,
      get series() { return chart[this.mode]; },
      get peak() { return this.series.bars[this.series.peak]; },
      get selected() { return this.chosen ?? this.series.peak; },
      get current() { return this.series.bars[this.selected]; },
    };
  }));

  function countUp(slide) {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches ||
        document.documentElement.dataset.motion === 'off') return;
    for (const element of slide.querySelectorAll('[data-count]')) {
      if (element.dataset.count) continue;
      const total = Number(element.textContent.replaceAll(',', ''));
      if (!Number.isSafeInteger(total) || total < 2) continue;
      element.dataset.count = 'played';
      // Keep the final number in the layout and accessibility tree throughout.
      const fixed = document.createElement('span');
      fixed.textContent = element.textContent;
      fixed.style.opacity = '0';
      const changing = document.createElement('span');
      changing.setAttribute('aria-hidden', 'true');
      element.replaceChildren(fixed, changing);
      const start = performance.now();
      function tick(now) {
        const progress = Math.max(0, (now - start) / 720);
        if (progress >= 1 || slide.hidden || !slide.isConnected) {
          element.textContent = fixed.textContent;
          return;
        }
        changing.textContent = Math.round(total * (1 - (1 - progress) ** 3)).toLocaleString('en');
        requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    }
  }

  document.addEventListener('alpine:init', () => Alpine.data('wrappedStory', () => ({
    story: null, index: 0, slides: [], touch: null, resume: null, storageKey: null,
    init() {
      this.story = this.$el;
      this.slides = Array.from(this.story.querySelectorAll('[data-wrapped-slide]'));
      this.chapters = this.slides.map(slide => ({
        category: slide.dataset.wrappedSlide,
        title: this.heading(slide),
        image: slide.querySelector('img[src]')?.getAttribute('src')
      }));
      const {resume, position, revision} = this.story.dataset;
      if (resume) {
        this.storageKey = 'yamtrack:wrapped:' + resume + ':' + this.slides.length;
        const [version, count, value] = position.split(':');
        let saved = version === revision && Number(count) === this.slides.length ? Number(value) : 0;
        if (!position) {
          try { saved = Number(localStorage.getItem(this.storageKey)); } catch {}
        }
        if (Number.isInteger(saved) && saved > 0 && saved < this.slides.length - 1) this.resume = saved;
      }
      this.show(0);
    },
    chapters: [], presenting: false,
    async togglePresentation() {
      if (this.presenting) {
        if (document.fullscreenElement === this.story) await document.exitFullscreen();
        this.presenting = false;
      } else {
        this.presenting = true;
        if (document.fullscreenEnabled) {
          try { await this.story.requestFullscreen(); } catch { /* Use viewport mode. */ }
        }
      }
      this.$nextTick(() => this.story.scrollTop = 0);
    },
    savePosition() {
      const {endpoint, revision, token} = this.story.dataset;
      const body = new URLSearchParams({revision, count: this.slides.length, index: this.index});
      // Serialize fast taps so a slower request cannot overwrite the last chapter.
      this.pending = (this.pending || Promise.resolve()).then(() =>
        fetch(endpoint, {method: 'POST', headers: {'X-CSRFToken': token}, body, keepalive: true})
      ).catch(() => { /* Keep the browser copy when offline. */ });
    },
    heading(slide) {
      return slide.querySelector('h1,h2').textContent.trim();
    },
    show(position) {
      if (!Number.isInteger(position) || position < 0 || position >= this.slides.length) return;
      const changed = this.index !== position;
      const current = this.slides[position];
      this.story.dataset.transition = this.slides[this.index].dataset.wrappedSlide === current.dataset.wrappedSlide
        ? 'chapter' : 'category';
      const restoreFocus = this.story.contains(document.activeElement);
      this.story.style.setProperty('--arrival', position < this.index ? '-1rem' : '1rem');
      this.index = position;
      if (this.presenting) this.story.scrollTop = 0;
      this.slides.forEach((slide, i) => { slide.hidden = i !== position; });
      countUp(this.slides[position]);
      if (!changed) return;
      if (this.storageKey) {
        this.savePosition();
        this.resume = position > 0 && position < this.slides.length - 1 ? position : null;
        try {
          if (this.resume === null) localStorage.removeItem(this.storageKey);
          else localStorage.setItem(this.storageKey, String(position));
        } catch { /* Navigation still works without storage. */ }
      }
      this.$nextTick(() => {
        const top = document.querySelector('.app-topbar')?.getBoundingClientRect().bottom || 0;
        if (!this.presenting && this.story.getBoundingClientRect().top < top) {
          this.story.scrollIntoView({block: 'start', behavior: 'instant'});
        }
        if (restoreFocus && (document.activeElement === document.body ||
            document.activeElement.disabled || !document.activeElement.getClientRects().length)) {
          const heading = this.slides[position].querySelector('h1,h2');
          heading.tabIndex = -1;
          heading.focus({preventScroll: true});
        }
      });
    },
    navigate(event) {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey ||
          event.target.closest('input,textarea,select,[contenteditable],dialog') ||
          document.querySelector('dialog[open]')) return;
      if (event.key === 'Escape' && this.presenting) {
        this.togglePresentation();
        return;
      }
      if (event.target !== document.body && !this.story.contains(event.target)) return;
      const positions = { ArrowLeft: this.index - 1, ArrowRight: this.index + 1,
        Home: 0, End: this.slides.length - 1 };
      if (!Object.hasOwn(positions, event.key)) return;
      event.preventDefault();
      this.show(positions[event.key]);
    },
    startSwipe(event) {
      this.touch = event.touches.length === 1 && !event.target.closest('button,a,input,select,summary')
        ? event.touches[0] : null;
    },
    swipe(event) {
      if (!this.touch) return;
      const dx = event.changedTouches[0].clientX - this.touch.clientX;
      const dy = event.changedTouches[0].clientY - this.touch.clientY;
      this.touch = null;
      if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 2) {
        this.show(this.index + (dx < 0 ? 1 : -1));
      }
    }
  })));
})();
