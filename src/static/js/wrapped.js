(() => {
  const lime = '#d3ff72';
  const white = '#fffaff';
  const pale = '#e0d5ff';

  // Only draw images that can safely be exported by the browser.
  function cover(url) {
    if (!/^https?:\/\//i.test(url)) return Promise.resolve(null);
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
    const bg = ctx.createLinearGradient(0, 0, 800, 1920);
    bg.addColorStop(0, '#1b1241');
    bg.addColorStop(.28, '#6131c6');
    bg.addColorStop(.62, '#261643');
    bg.addColorStop(1, '#100f23');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);
    ctx.strokeStyle = '#d9c6ff55';
    ctx.lineWidth = 3;
    for (let i = 0; i < 21; i++) {
      ctx.beginPath();
      ctx.ellipse(975, 312, 122 + i * 18, 210 + i * 24, .81, 0, Math.PI * 2);
      ctx.stroke();
    }
    text('Yamtrack', 70, 116, 56);
    text('W R A P P E D', 69, 187, 34, pale);
    text(data.year, 54, 457, 305, lime);
    const total = data.total || data.activities.toLocaleString('en');
    text(total, 70, 633, total.length > 11 ? 104 : 132);
    const timeLabel = data.has_music ? 'Watch, play, reading & music time' : 'Combined watch, play & reading time';
    text(data.total ? timeLabel : 'Activities logged', 75, 698, 39, pale, 940, 500);
    panel(64, 770, 952, 196, 40, '#150d35ad');
    const stats = [[data.days, 'Active days'], [data.streak, 'Day streak'], [data.activities, 'Activities']];
    stats.forEach(([value, name], i) => {
      const x = 106 + i * 306;
      text(value.toLocaleString('en'), x, 866, 66, lime, 275);
      text(name, x, 921, 32, pale, 275, 600);
    });
    const rows = data.favorites;
    const step = 590 / Math.max(rows.length, 1);
    rows.forEach((row, i) => {
      const y = 1005 + i * step + (step - 164) / 2;
      const image = images[i];
      ctx.save();
      panel(70, y, 132, 164, 20, ['#623caa', '#235770', '#87395b'][i]);
      ctx.clip();
      if (image) {
        const scale = Math.max(132 / image.naturalWidth, 164 / image.naturalHeight);
        const w = image.naturalWidth * scale, h = image.naturalHeight * scale;
        ctx.drawImage(image, 136 - w / 2, y + 82 - h / 2, w, h);
      } else {
        ctx.textAlign = 'center';
        text(Array.from(row.title)[0] || '★', 136, y + 108, 76);
      }
      ctx.restore();
      text(row.label.toUpperCase(), 240, y + 36, 29, pale, 770, 600);
      text(row.title, 238, y + 101, 51, white, 770);
      text(row.value, 240, y + 154, 36, lime, 770, 600);
    });
    panel(64, 1640, 952, 3, 1, '#ffffff40');
    if (data.profile) text(data.profile, 70, 1742, 70, lime);
    else text('My year in media', 70, 1742, 64, lime);
    const footer = data.marathon ? data.episodes + ' in a row · ' + data.marathon
      : data.peak ? 'Peak month · ' + data.peak : 'Yamtrack Wrapped · ' + data.year;
    text(footer, 72, 1816, 40, white, 930, 600);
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

  document.addEventListener('alpine:init', () => Alpine.data('wrappedStory', () => ({
    index: 0, slides: [], touch: null,
    init() {
      this.slides = Array.from(this.$el.querySelectorAll('[data-wrapped-slide]'));
      this.show(0);
    },
    heading(slide) {
      return slide.querySelector('h1,h2').textContent.trim();
    },
    show(position) {
      if (position < 0 || position >= this.slides.length) return;
      const changed = this.index !== position;
      const restoreFocus = this.$el.contains(document.activeElement);
      this.index = position;
      this.slides.forEach((slide, i) => { slide.hidden = i !== position; });
      if (!changed) return;
      this.$nextTick(() => {
        const top = document.querySelector('.app-topbar')?.getBoundingClientRect().bottom || 0;
        if (this.$el.getBoundingClientRect().top < top) {
          this.$el.scrollIntoView({block: 'start', behavior: 'instant'});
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
      if (event.target !== document.body && !this.$el.contains(event.target)) return;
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
