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

  async function makeCard(data, draw, photoUrl, wide) {
    const canvas = document.createElement('canvas');
    canvas.width = wide ? 1920 : 1080;
    canvas.height = wide ? 1080 : 1920;
    const ctx = canvas.getContext('2d');
    const [images, photo, logo] = await Promise.all([
      Promise.all(data.favorites.map(row => cover(row.image))),
      cover(photoUrl),
      draw === drawSummary ? cover(document.querySelector('[data-card-logo]')?.dataset.cardLogo) : null
    ]);
    if (photoUrl && !photo) throw new Error('Photo unavailable');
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
    if (draw === drawSummary) drawSummary({ctx, text, panel}, data, images, photo, logo, wide);
    else if (wide) drawWide({ctx, text, panel}, data, images);
    else draw({ctx, text, panel}, data, images, photo);
    return new Promise((resolve, reject) => canvas.toBlob(
      blob => blob ? resolve(blob) : reject(new Error('PNG unavailable')), 'image/png'
    ));
  }

  // Fit the complete artwork into the slot, including posters and landscape stills.
  function thumbnail(ctx, panel, image, x, y, size) {
    const scale = size / Math.max(image.naturalWidth, image.naturalHeight);
    const w = image.naturalWidth * scale, h = image.naturalHeight * scale;
    const left = x + (size - w) / 2, top = y + (size - h) / 2;
    ctx.save();
    panel(left, top, w, h, Math.min(w, h) * .14, '#151025');
    ctx.clip();
    ctx.drawImage(image, left, top, w, h);
    ctx.restore();
  }

  function drawWide({ctx, text, panel}, data, images) {
    const musical = data.plays != null;
    const accent = data.accent || (musical ? '#99ffcd' : lime);
    const bg = ctx.createLinearGradient(0, 0, 1700, 1080);
    bg.addColorStop(0, data.glow || (musical ? '#046855' : '#5828c8'));
    bg.addColorStop(.72, '#18132d');
    bg.addColorStop(1, '#282052');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, 1920, 1080);
    ctx.save();
    ctx.translate(660, 300);
    ctx.rotate(-.55);
    for (let i = 0; i < 22; i++) {
      ctx.beginPath();
      ctx.ellipse(0, 0, 180 + i * 36, 90 + i * 18, 0, 0, Math.PI * 2);
      ctx.lineWidth = 3;
      ctx.strokeStyle = '#ffffff19';
      ctx.stroke();
    }
    ctx.restore();
    text('Yamtrack   /   Wrapped', 86, 132, 47);
    text(data.category || (musical ? 'Music' : 'Your year in media'), 90, 275, 46, white, 700);
    text(data.year, 68, 505, 245, accent, 730, 900, true);
    const headline = data.title || data.time || data.total || data.activities + ' activities';
    text(headline, 86, 668, 76, white, 735, 850, true);
    text(data.subtitle || data.profile || '', 90, 746, 40, pale, 725, 600);
    const stats = musical ? [data.plays + ' plays', data.sessions + ' sessions']
      : data.category ? ['Chapter ' + (data.index + 1), data.category]
      : [data.days + ' active days', data.streak + ' day streak'];
    panel(90, 852, 700, 4, 2, '#ffffff40');
    text(stats.join('   ·   '), 90, 952, 42, accent, 720, 750, true);
    const entries = data.favorites.length ? data.favorites : [
      {label: 'Activities', title: data.activities?.toLocaleString('en') || data.category},
      {label: 'Peak month', title: data.peak}
    ].filter(row => row.title);
    const step = Math.min(290, 940 / Math.max(entries.length, 1));
    entries.forEach((row, i) => {
      const y = 540 + step * (i - entries.length / 2);
      const mid = y + step / 2 - 7;
      const color = row.color || accent;
      panel(860, y, 980, step - 14, 36, '#ffffff10');
      if (images[i]) thumbnail(ctx, panel, images[i], 888, mid - 65, 130);
      else text(String(i + 1).padStart(2, '0'), 905, mid + 28, 79, color);
      text(row.label || data.category, 1050, mid - 35, 29, color, 750);
      text(row.title || '—', 1050, mid + 21, 48, white, 748);
      text(row.value || '', 1050, mid + 65, 31, pale, 750, 600);
    });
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

  // Use only visible entries from the selected chapter, including its active filters.
  function chapterData(scene, year, index, group) {
    const visible = selector => [...scene.querySelectorAll(selector)].filter(el => el.getClientRects().length);
    const label = el => {
      if (!el) return '';
      const copy = el.cloneNode(true);
      copy.querySelectorAll('[aria-hidden=true],svg,.sr-only').forEach(child => child.remove());
      return copy.textContent.replace(/\s+/g, ' ').trim();
    };
    const favorites = [];
    function add(el, title, value) {
      if (!title || favorites.length >= 5) return;
      favorites.push({title, value, image: el.querySelector('img[src]')?.getAttribute('src')});
    }
    const style = getComputedStyle(scene);
    const base = {year, index, category: scene.dataset.wrappedSlide, favorites,
      accent: style.getPropertyValue('--accent').trim() || lime,
      glow: style.getPropertyValue('--glow').trim() || '#5431a7'};
    if (group) {
      for (const row of group.querySelectorAll('.channel-ranking li')) {
        add(row, label(row.querySelector('strong')), [...row.querySelector('small').children].map(label).join(' · '));
      }
      return {...base, title: label(group.querySelector('summary strong')),
        subtitle: label(group.querySelector('h3')) + ' · ' + label(group.querySelector('.wrapped-group-time'))};
    }
    const filters = visible('.music-tabs [aria-pressed=true],.show-switch [aria-pressed=true]').map(label);
    const month = scene.querySelector('.sound-timeline + select');
    if (month) filters.unshift(label(month.selectedOptions[0]));
    const subtitle = filters.join(' · ') || label(visible('.eyebrow')[0]);
    const title = label(scene.querySelector('h2'));
    if (scene.matches('.twins-story')) {
      for (const row of visible('.twins-list li')) {
        add(row, label(row.querySelector('strong')),
          ['small', 'span', 'b'].map(tag => label(row.querySelector(tag))).filter(Boolean).join(' · '));
      }
      if (!favorites.length) {
        for (const row of visible('.twins-split span')) add(row, label(row), 'With music');
      }
      return {...base, title, subtitle: 'Estimated overlap · ' +
        label(scene.querySelector('.twins-meter b')) + ' · ' + label(scene.querySelector('.twins-record'))};
    }
    if (scene.matches('.evolution-story')) {
      for (const row of visible('.evolution-grid li')) {
        const [before, now] = row.querySelectorAll('.evolution-pick');
        const names = [before, now].map(pick => label(pick.querySelector('strong')));
        const values = [before, now].map(pick => label(pick.querySelector('b')));
        add(now, names[0] === names[1] ? names[1] : names.join(' → '),
          label(row.querySelector('h3')) + ' · ' + values.join(' → ') + ' · ' + label(row.querySelector('.evolution-heading span')));
      }
      return {...base, title, subtitle};
    }
    if (scene.matches('.discovery-story')) {
      for (const row of visible('.discovery-grid li')) {
        add(row, label(row.querySelector('strong')),
          label(row.querySelector('p')) + ' · ' + label(row.querySelector('b')));
      }
      return {...base, title, subtitle: label(scene.querySelector('[data-count]')) + ' new · ' +
        label(scene.querySelector('.discovery-share'))};
    }
    if (scene.matches('.sound-artist')) {
      const artist = scene.querySelector('.sound-portrait + strong');
      add(scene, label(artist), label(artist.nextElementSibling));
    }
    for (const row of visible('.wrap-deltas > div,.rhythm-grid > div')) {
      if (row.closest('.wrap-deltas')) {
        add(row, label(row.querySelector('small')), label(row.querySelector('strong')) + ' · ' + label(row.querySelector(':scope > span')));
      } else {
        add(row, label(row.querySelector('h3')), 'Timed activities');
      }
    }
    for (const row of visible('.wrap-month-grid li,.wrap-month-grid summary,.wrap-credit-grid li')) {
      if (row.matches('summary')) {
        add(row, label(row.querySelector('b')), label(row).replace(/^\S+\s*/, ''));
      } else if (row.closest('.wrap-month-grid')) {
        add(row, label(row.querySelector('strong')), label(row.querySelector('b')) + ' · ' + label(row.querySelector('small')));
      } else {
        add(row, label(row.querySelector('strong')), label(row.closest('div').querySelector('h3')) + ' · ' + label(row.querySelector('b')));
      }
    }
    for (const row of visible('.wrap-highlight')) add(row, label(row.querySelector('b')), label(row));
    for (const row of visible('.day-path li')) {
      add(row, label(row.querySelector('strong')),
        [label(row.querySelector('time')), label(row.querySelector('small')),
         label(row.querySelector('b'))].filter(Boolean).join(' · '));
    }
    for (const row of visible('.era-panel')) {
      const leader = label(row.querySelector('strong'));
      add(row, [label(row.querySelector('h3')), leader].filter(Boolean).join(' · '),
        label(row.querySelector('small')) + ' · ' + label(row.querySelector('b')));
    }
    for (const row of visible('.peak-grid li')) {
      add(row, label(row.querySelector('strong')),
        label(row.querySelector('b')) + ' · ' + label(row.querySelector('small')));
    }
    for (const row of visible('.show-list li,.music-list li,.gallery li,.channel-label,.genre-row,.atlas-lists button,.atlas-lists p,.seasonal-tracks li,.milestone-card,.show-feature,.show-runners li')) {
      const name = row.querySelector('strong,div > a') || row.querySelector('span');
      if (row.closest('.music-list')) {
        const track = row.querySelector('div');
        const trackName = track.cloneNode(true);
        trackName.querySelector('small')?.remove();
        add(row, trackName.textContent.trim(),
          [label(track.querySelector('small')), label(row.lastElementChild)].filter(Boolean).join(' · '));
      } else if (row.closest('.show-list')) {
        add(row, label(name), [...row.lastElementChild.children].map(label).filter(Boolean).join(' · '));
      } else if (row.matches('.show-feature')) {
        add(row, label(name), label(row.querySelector('.show-stat, p')));
      } else if (row.closest('.seasonal-tracks') || row.matches('.milestone-card')) {
        add(row, label(name), label(row.querySelector('small')));
      } else if (row.closest('.gallery')) {
        add(row, label(name), label(row.querySelector('p')) + ' · ' + label(row.lastElementChild));
      } else {
        add(row, label(name), label(row.lastElementChild));
      }
    }
    for (const row of visible('.wrapped-group > summary,.rankings > p,.year-compare tbody tr')) {
      if (row.matches('tr')) {
        add(row, label(row.cells[0]), label(row.cells[1]) + ' → ' + label(row.cells[2]) + '  ·  ' + label(row.cells[3]));
      } else {
        const detail = [label(row.querySelector('small')), label(row.querySelector('.wrapped-group-time'))];
        add(row, label(row.querySelector('strong') || row), detail.filter(Boolean).join(' · '));
      }
    }
    for (const stat of visible('.streak-number,.music-time,.spotlight-totals,.dial strong,.show-days .show-stat,.monthly-detail > p,.habit-center,.habit-copy > p:not(.eyebrow),.persona-story h2 + p')) {
      if (stat.matches('.monthly-detail > p')) {
        add(stat, label(stat.firstElementChild), label(stat.lastElementChild));
        continue;
      }
      if (stat.matches('.spotlight-totals')) {
        add(stat, ...label(stat).split(' · '));
        continue;
      }
      add(stat, label(stat), stat.matches('.streak-number') ? label(scene.querySelector('.streak-range')) :
        stat.matches('.dial strong') ? 'Combined time' : '');
    }
    for (const row of visible('dl > div,.spotlight-formats li,.sound-single,.facts > p')) {
      const dt = row.querySelector('dt');
      const dd = row.querySelector('dd');
      const name = row.querySelector('strong');
      if (dt && dd) {
        add(row, label(dt), name ? [label(name), label(dd.querySelector('span'))].filter(Boolean).join(' · ') : label(dd));
      } else if (row.closest('.facts')) {
        add(row, row.firstChild.textContent.trim(), label(name));
      } else {
        add(row, label(name || row), label(row.querySelector('.eyebrow')));
      }
    }
    if (!favorites.length) {
      for (const el of visible('h2 + p,.note,.months li[title]')) {
        if (el.matches('li') && !el.querySelector('.peak')) continue;
        add(el, el.title || label(el), '');
      }
    }
    return {...base, title, subtitle};
  }

  function drawChapter({ctx, text, panel}, data, images) {
    const {accent, glow, favorites} = data;
    const bg = ctx.createLinearGradient(0, 0, 440, 1900);
    bg.addColorStop(0, glow);
    bg.addColorStop(.52, '#19132f');
    bg.addColorStop(1, '#100c20');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, 1080, 1920);
    ctx.save();
    ctx.translate(980, 80);
    ctx.rotate(-.63);
    ctx.strokeStyle = accent;
    ctx.lineWidth = 17;
    for (let i = 0; i < 9; i++) {
      ctx.globalAlpha = .85 - i * .09;
      ctx.beginPath();
      ctx.ellipse(0, 0, 170 + 36 * i, 80 + 27 * i, 0, 0, 2 * Math.PI);
      ctx.stroke();
    }
    ctx.restore();
    text('Yamtrack   /   Wrapped ' + data.year, 72, 112, 42);
    text(data.category.toUpperCase(), 72, 334, 39, accent);
    text(data.title, 68, 457, data.title.length > 28 ? 60 : 94, white, 940, 900, data.title.length <= 28);
    text(data.subtitle, 74, 540, 39, pale, 922, 500);
    const step = Math.min(290, 1090 / Math.max(1, favorites.length));
    const top = 625 + (1090 - step * favorites.length) / 2;
    favorites.forEach((row, i) => {
      const y = top + i * step;
      const mid = y + (step - 20) / 2;
      panel(60, y, 960, step - 20, 42, i ? '#ffffff10' : glow);
      const img = images[i];
      if (img) {
        thumbnail(ctx, panel, img, 92, mid - 75, 150);
      } else {
        text(String(i + 1).padStart(2, '0'), 112, mid + 27, 86, accent);
      }
      const size = row.title.length > 26 ? 41 : 52;
      ctx.font = '800 ' + size + 'px Inter, Arial, sans-serif';
      let first = row.title, second = '';
      if (ctx.measureText(first).width > 695) {
        const words = first.split(' ');
        let split = 1;
        while (split < words.length && ctx.measureText(words.slice(0, split + 1).join(' ')).width <= 695) split++;
        first = words.slice(0, split).join(' ');
        second = words.slice(split).join(' ');
      }
      const yText = mid + (row.value ? -6 : 17) - (second ? 22 : 0);
      text(first, 280, yText, size, white, 695);
      if (second) text(second, 280, yText + 48, size, white, 695);
      if (row.value) text(row.value, 280, mid + (second ? 72 : 54), 37, pale, 695, 500);
    });
    panel(72, 1780, 936, 3, 1, '#ffffff40');
    text('CHAPTER  ' + String(data.index + 1).padStart(2, '0'), 72, 1853, 32, accent);
    text(data.year, 878, 1853, 46, white, 135);
  }

  function drawSummary({ctx, text, panel}, data, images, photo, logo, wide) {
    const {width, height} = ctx.canvas;
    const bg = ctx.createLinearGradient(0, 0, wide ? width : 350, height);
    bg.addColorStop(0, '#5123aa');
    bg.addColorStop(.52, '#181134');
    bg.addColorStop(1, '#100e22');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, width, height);

    function glow(x, y, radius, color) {
      const light = ctx.createRadialGradient(x, y, 0, x, y, radius);
      light.addColorStop(0, color);
      light.addColorStop(1, color.slice(0, 7) + '00');
      ctx.fillStyle = light;
      ctx.fillRect(0, 0, width, height);
    }
    glow(735, 178, 640, '#ff669aab');
    glow(28, 590, 650, '#5847ffaa');
    glow(width, height, 700, '#5033bf77');

    function spark(x, y, r, color) {
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.moveTo(x, y - r);
      for (const [dx, dy] of [[r, 0], [0, r], [-r, 0], [0, -r]]) {
        ctx.quadraticCurveTo(x, y, x + dx, y + dy);
      }
      ctx.fill();
    }

    // Center on a full square for artists and channels, retaining poster proportions elsewhere.
    function artwork(row, image, cx, cy, h, frame = false) {
      const square = ['youtube', 'music'].includes(row.kind) ||
        (image && image.naturalWidth >= image.naturalHeight);
      const w = square ? h : h * 2 / 3;
      const radius = row.kind === 'music' ? h / 2 : h * .12;
      ctx.save();
      ctx.translate(cx, cy);
      if (frame) {
        ctx.shadowColor = '#10062499';
        ctx.shadowBlur = 34;
        ctx.shadowOffsetY = 18;
        panel(-w / 2 - 5, -h / 2 - 5, w + 10, h + 10, radius + 5, white);
        ctx.shadowColor = 'transparent';
      }
      panel(-w / 2, -h / 2, w, h, radius, row.color);
      ctx.clip();
      if (image) {
        const scale = Math.max(w / image.naturalWidth, h / image.naturalHeight);
        const iw = image.naturalWidth * scale, ih = image.naturalHeight * scale;
        ctx.drawImage(image, -iw / 2, -ih / 2, iw, ih);
      } else {
        ctx.textAlign = 'center';
        text(Array.from(row.title.trim())[0]?.toUpperCase() || '✦', 0, h * .18, h * .52,
          '#201638', w * .85, 900, true);
      }
      ctx.restore();
    }

    // Keep the identity, statistics and personal record together in landscape.
    ctx.save();
    if (wide) ctx.scale(.9, .9);
    ctx.save();
    ctx.translate(828, 234);
    ctx.rotate(-.53);
    for (let i = 0; i < 17; i++) {
      ctx.beginPath();
      ctx.ellipse(0, 0, 182 + i * 22, 126 + i * 11, 0, 0, Math.PI * 2);
      ctx.lineWidth = i === 6 ? 6 : 2;
      ctx.strokeStyle = i === 6 ? '#ffc5d799' : '#ffeaff45';
      ctx.stroke();
    }
    ctx.restore();
    if (logo) ctx.drawImage(logo, 60, 56, 76, 76);
    text('Yamtrack', logo ? 152 : 60, 110, 48, white);
    text('W R A P P E D', 64, 203, 33, pale);
    ctx.save();
    ctx.letterSpacing = '-13px';
    text(data.year, 46, 395, 230, lime, 470, 900, true);
    ctx.restore();

    const covers = data.favorites.map((row, i) => ({row, image: images[i]}))
      .filter(pick => pick.image).slice(0, 3);
    const center = wide ? 766 : 790;
    for (let i = covers.length - 1; i >= 0; i--) {
      const {row, image} = covers[i];
      const side = i === 2 ? -1 : i;
      const dx = covers.length === 2 ? (i ? 70 : -55) : side * 108;
      ctx.save();
      ctx.translate(center + dx, 247 + Math.abs(side) * 23);
      ctx.rotate(i ? side * .25 : -.07);
      const square = ['youtube', 'music'].includes(row.kind) || image.naturalWidth >= image.naturalHeight;
      artwork(row, image, 0, 0, (i ? 258 : 314) * (square ? .74 : 1), true);
      ctx.restore();
    }
    if (!covers.length) spark(center, 241, 150, lime);
    spark(559, 109, 39, white);
    if (photo) artwork({kind:'music', color:lime}, photo, 925, 366, 142, true);
    else spark(948, 396, 53, lime);

    const profile = data.profile || 'My year in media';
    text(profile, 62, 525, 72, white, 950, 850, true);
    const total = data.total || data.activities.toLocaleString('en');
    panel(52, 576, 976, 359, 44, '#0f0d26cd');
    text(data.total ? 'COMBINED TIME' : 'ACTIVITIES LOGGED', 92, 638, 27, pale);
    text(total, 86, 742, 108, white, 900, 850, true);
    let left = 92;
    for (const slice of data.slices) {
      const size = 896 * slice.share / 100;
      if (size > 4) panel(left, 777, size - 4, 12, 6, slice.color);
      left += size;
    }
    if (!data.slices.length) panel(left, 777, 896, 4, 2, '#ffffff40');
    const stats = [[data.days, 'Active days'], [data.streak, 'Day streak']];
    if (data.total) stats.push([data.activities, 'Activities']);
    stats.forEach(([value, name], i) => {
      const x = 92 + i * 924 / stats.length;
      text(value.toLocaleString('en'), x, 858, 58, lime, 276, 800, true);
      text(name, x, 899, 30, pale, 276, 600);
    });

    const footer = wide ? 1010 : 1772;
    const detail = data.marathon ? data.episodes + ' episodes in a row · ' + data.marathon
      : data.peak ? 'Peak month · ' + data.peak : 'My year in media';
    spark(99, footer + 28, 42, lime);
    text(data.marathon ? 'MARATHON' : 'HIGHLIGHT', 166, footer, 26, lime);
    text(detail, 166, footer + 61, 43, white, 842, 750);
    ctx.restore();

    const x = wide ? 992 : 56;
    const w = width - x - 56;
    const top = wide ? 65 : 991;
    const area = wide ? 910 : 666;
    const rows = data.favorites;
    text(rows.length ? 'MY FAVORITES' : 'MY YEAR', x + 5, top + 20, 29, pale);
    panel(x + 275, top + 8, w - 275, 2, 1, '#ffffff3b');
    if (!rows.length) {
      // Sparse recaps still get a graphic even when there are no ranked titles.
      const mid = top + area / 2 + 40;
      for (let i = 0; i < 9; i++) {
        const r = 190 - i * 13;
        spark(x + w * .5 + (i - 4) * 64, mid + Math.sin(i * .8) * 70, r,
          ['#795dfa', '#ffa1bd', lime][i % 3]);
      }
      return;
    }
    const step = Math.min(290, area / rows.length);
    rows.forEach((row, i) => {
      const y = top + 56 + (area - step * rows.length) / 2 + i * step;
      const mid = y + (step - 12) / 2;
      const size = Math.min(step - 30, 180);
      const tx = x + size + 42;
      const right = x + w - 28;
      const gradient = ctx.createLinearGradient(x, 0, x + w, 0);
      gradient.addColorStop(0, row.color + '36');
      gradient.addColorStop(1, '#ffffff0d');
      panel(x, y, w, step - 12, 30, gradient);
      artwork(row, images[i], x + size / 2 + 16, mid, size);
      const labelY = mid - (step > 160 ? 29 : 15);
      const valueWidth = row.value ? 280 : 0;
      text(row.label.toUpperCase(), tx, labelY, 27, row.color, right - tx - valueWidth - 10, 750, true);
      if (row.value) {
        ctx.save();
        ctx.textAlign = 'right';
        text(row.value, right, labelY, 29, pale, valueWidth, 650, true);
        ctx.restore();
      }
      const titleWidth = right - tx;
      const sizeTitle = step > 160 ? 49 : 44;
      ctx.font = '800 ' + sizeTitle + 'px Inter, Arial, sans-serif';
      if (step > 160 && ctx.measureText(row.title).width > titleWidth) {
        ctx.font = '800 39px Inter, Arial, sans-serif';
        const words = row.title.trim().split(/\s+/);
        let line = words.shift();
        while (words.length && ctx.measureText(line + ' ' + words[0]).width <= titleWidth) {
          line += ' ' + words.shift();
        }
        text(line, tx, mid + 17, 39, white, titleWidth);
        if (words.length) text(words.join(' '), tx, mid + 60, 39, white, titleWidth);
      } else {
        text(row.title, tx, mid + 38, sizeTitle, white, titleWidth);
      }
    });
  }

  document.addEventListener('alpine:init', () => Alpine.data('wrappedCard', () => ({
    observer: null, disposed: false, element: null,
    isSummary: false, generation: 0, wide: false,
    orient(wide) {
      if (this.wide === wide) return;
      this.wide = wide;
      this.clearCard();
      this.prepare();
    },
    cardUrl: '', canShare: false, file: null, preparing: false, message: '',
    init() {
      this.element = this.$el;
      const preview = this.element.hasAttribute('data-chapter-card');
      this.isSummary = (preview ? this.slides[this.index] : this.element).matches('.opening,.closing,.finale');
      if (this.isSummary) {
        this.$watch('includePhoto', () => {
          if (!this.generation) return;
          this.clearCard();
          this.prepare();
        });
      }
      if (preview) return this.prepare();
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
      this.clearCard();
    },
    clearCard() {
      if (this.cardUrl) URL.revokeObjectURL(this.cardUrl);
      this.cardUrl = '';
      this.file = null;
      this.canShare = false;
      this.preparing = false;
    },
    async prepare() {
      if (this.preparing || this.cardUrl) return;
      const generation = ++this.generation;
      const withPhoto = this.isSummary && this.includePhoto;
      this.preparing = true;
      this.message = 'Preparing your card…';
      try {
        const preview = this.element.hasAttribute('data-chapter-card');
        const scene = preview ? this.slides[this.index] : this.element;
        const link = this.element.querySelector('[download]');
        const music = scene.hasAttribute('data-music-card');
        const summary = music ? musicData(scene) : JSON.parse(document.getElementById('wrapped-card-data').textContent);
        const chapter = preview && !music && !this.isSummary;
        const data = chapter ? chapterData(scene, summary.year, this.index, this.exportGroup) : summary;
        if (preview) link.download = 'Yamtrack-Wrapped-' + summary.year + '-' + (this.index + 1) + '.png';
        const photoUrl = withPhoto ? this.story.querySelector('.wrap-welcome img').getAttribute('src') : '';
        const blob = await makeCard(data, music ? drawMusic : chapter ? drawChapter : drawSummary, photoUrl, this.wide);
        if (this.disposed || generation !== this.generation) return;
        this.cardUrl = URL.createObjectURL(blob);
        this.message = this.wide ? 'PNG · 1920 × 1080' : 'PNG · 1080 × 1920';
        if (navigator.canShare && navigator.share) {
          this.file = new File([blob], link.download, {type: 'image/png'});
          this.canShare = navigator.canShare({files: [this.file]});
        }
      } catch {
        if (!this.cardUrl && generation === this.generation) this.message = withPhoto
          ? 'Could not create your card. Retry or turn off the profile photo.'
          : 'Could not create your card. Try again.';
      } finally {
        if (generation === this.generation) this.preparing = false;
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

  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  function motionEnabled() {
    return !reducedMotion.matches && document.documentElement.dataset.motion !== 'off';
  }

  function lightScene(slide) {
    // Reuse loaded artwork. No pixel readback, extra downloads or CORS dependency.
    if (slide.matches('.opening,.closing,.finale') || slide.querySelector('.wrap-light')) return;
    const source = slide.querySelector('img[src]:not([hidden])');
    if (!source) return;
    function paint() {
      if (slide.hidden || !source.naturalWidth || slide.querySelector('.wrap-light')) return;
      const light = document.createElement('canvas');
      light.width = light.height = 8;
      light.className = 'wrap-light';
      light.setAttribute('aria-hidden', 'true');
      const ctx = light.getContext('2d');
      if (!ctx) return;
      ctx.drawImage(source, 0, 0, 8, 8);
      slide.append(light);
    }
    if (source.complete) paint();
    else source.addEventListener('load', paint, {once: true});
  }

  function countUp(slide) {
    if (!motionEnabled()) return;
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
        if (progress >= 1 || slide.hidden || !slide.isConnected || !motionEnabled()) {
          element.textContent = fixed.textContent;
          return;
        }
        changing.textContent = Math.round(total * (1 - (1 - progress) ** 3)).toLocaleString('en');
        requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    }
  }

  const chapterIcons = {
    Highlights: 'M12 2l3 7 7 1-5 5 1 7-6-4-6 4 1-7-5-5 7-1z',
    'TV Shows': 'M3 7h18v14H3zM7 2l5 5 5-5',
    Movies: 'M3 4h18v16H3zM8 4v16M16 4v16M3 10h5m8 0h5M3 15h5m8 0h5',
    YouTube: 'M2 5h20v14H2zM10 9l5 3-5 3z',
    Music: 'M9 17V5l12-3v12M9 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0M21 14a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
    Games: 'M6 6h12q3 0 4 12l-2 2-5-5H9l-5 5-2-2Q3 6 6 6M6 11h4m-2-2v4m7-3h1m1 2h1',
    Reading: 'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
    Insights: 'M4 20v-6h3v6zM11 20V4h3v16zM18 20V9h3v11z',
    Memories: 'M3 12a9 9 0 1 0 3-7L3 8m0-5v5h5m4-1v6l4 2',
    Finale: 'M5 22V3h14l-3 5 3 5H5',
    Library: 'M3 4h4v16H3zM9 4h4v16H9zM15 5l4-1 3 15-4 1z'
  };

  function chapterSeconds(slide) {
    if (slide.matches('.opening,.finale')) return 6;
    if (slide.matches('.year-compare,.evolution-story,.monthly-story,.sound-months,.era-story,.perfect-day') ||
        slide.querySelector('table,.wrap-playlist,.atlas-lists,li:nth-child(8)')) return 15;
    if (slide.querySelector('li:nth-child(4),.show-switch,.music-tabs,details,dl > div:nth-child(4)')) return 12;
    return slide.matches('.persona-story,.streak-story,.sound-artist,.sound-card') ? 8 : 10;
  }

  function tourLength(chapters, sequence) {
    // Both entry buttons skip the opening. Playback stops on arrival at the finale.
    const seconds = sequence.slice(1, -1).reduce((sum, i) => sum + chapters[i].seconds, 0);
    if (!seconds) return '';
    const duration = seconds < 60 ? seconds + 's' : Math.floor(seconds / 60) + 'm' +
      (seconds % 60 ? ' ' + seconds % 60 + 's' : '');
    return sequence.length + ' chapters · ≈ ' + duration;
  }

  function expressChapters(slides) {
    if (slides.length <= 10) return [];
    const limit = Math.min(12, Math.max(10, Math.ceil(slides.length / 2)));
    const picks = new Set([0, slides.length - 1]);
    const closing = slides.findIndex(slide => slide.matches('.closing'));
    if (closing > 0) picks.add(closing);
    // Reserve room for different formats before adding more detail from any one.
    const priorities = [
      '.highlights', '.time', '.show-run', '.channel-story', '.gaming-story',
      '.cinema-story.media-story', '.music-story.media-story', '.reading-story',
      '.discovery-story', '.evolution-story', '.obsessions', '.perfect-day', '.era-story', '.persona-story', '.best-story', '.streak-story', '.show-chart',
      '.sound-ranking', '.monthly-story', '.year-compare', '.spotlight-story'
    ];
    for (const selector of priorities) {
      if (picks.size >= limit) break;
      const i = slides.findIndex(slide => slide.matches(selector));
      if (i !== -1) picks.add(i);
    }
    // Sparse and older recaps can have different chapters. Fill whole categories first.
    const covered = new Set([...picks].map(i => slides[i].dataset.wrappedSlide));
    for (let i = 1; i < slides.length - 1 && picks.size < limit; i++) {
      const category = slides[i].dataset.wrappedSlide;
      if (!covered.has(category)) {
        picks.add(i);
        covered.add(category);
      }
    }
    for (let i = 1; i < slides.length - 1 && picks.size < limit; i++) picks.add(i);
    return [...picks].sort((a, b) => a - b);
  }

  function celebrate(slide) {
    if ((!slide.matches('.finale') && !slide.querySelector('.best-total')) ||
        slide.dataset.celebrated || !motionEnabled()) return;
    slide.dataset.celebrated = 'true';
    const burst = document.createElement('div');
    burst.className = 'record-burst';
    burst.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 24; i++) {
      const piece = document.createElement('i');
      piece.style.left = (i * 37 % 100) + '%';
      piece.style.setProperty('--drift', (i * 17 % 11 - 5) + 'rem');
      piece.style.animationDelay = (i * 83 % 480) + 'ms';
      burst.append(piece);
    }
    slide.append(burst);
    setTimeout(() => burst.remove(), 2200);
  }

  document.addEventListener('alpine:init', () => Alpine.data('wrappedStory', () => ({
    includePhoto: false,
    exportGroup: null,
    openExport(group = null) {
      this.pause();
      this.exportGroup = group;
      this.$refs.export.showModal();
      this.exporting = true;
    },
    story: null, index: 0, slides: [], touch: null, resume: null, storageKey: null, exporting: false,
    init() {
      this.story = this.$el;
      for (const image of this.story.querySelectorAll('.artwork img,.closing-tile img')) {
        const fit = () => (image.closest('.closing-tile') || image).classList.toggle(
          'square-art', image.naturalWidth > 0 && image.naturalWidth >= image.naturalHeight
        );
        if (image.complete) fit();
        else image.addEventListener('load', fit, {once: true});
      }
      this.slides = Array.from(this.story.querySelectorAll('[data-wrapped-slide]'));
      this.highlightIndex = this.slides.findIndex((slide, i) => i > 0 && slide.dataset.wrappedSlide === 'Highlights');
      this.expressChapters = expressChapters(this.slides);
      this.chapters = this.slides.map(slide => ({
        category: slide.dataset.wrappedSlide,
        seconds: chapterSeconds(slide),
        title: this.heading(slide),
        image: slide.querySelector('img[src]')?.getAttribute('src')
      }));
      this.fullLength = tourLength(this.chapters, this.chapters.map((_, i) => i));
      this.expressLength = tourLength(this.chapters, this.expressChapters);
      this.groups = [...new Set(this.chapters.map(c => c.category))].map(category => ({
        category, icon: chapterIcons[category] || chapterIcons.Library,
        entries: this.chapters.map((chapter, i) => ({...chapter, i})).filter(c => c.category === category)
      }));
      const {resume, position, revision} = this.story.dataset;
      if (resume) {
        const key = 'yamtrack:wrapped:' + resume + ':' + this.slides.length;
        this.storageKey = key + ':' + revision + ':pending';
        const [version, count, value] = position.split(':');
        let saved = version === revision && Number(count) === this.slides.length ? Number(value) : 0;
        try {
          const local = localStorage.getItem(this.storageKey);
          if (local !== null && Number.isInteger(Number(local)) && this.slides[Number(local)]) {
            saved = this.unsaved = Number(local);
            this.flushPosition();
          } else if (!position) {
            saved = Number(localStorage.getItem(key));
          }
        } catch { /* Storage may be disabled. */ }
        if (Number.isInteger(saved) && saved > 0 && saved < this.slides.length - 1) this.resume = saved;
      }
      this.show(0);
    },
    chapters: [], highlightIndex: -1, presenting: false, express: false, expressChapters: [],
    playing: false, timer: null, groups: [], category: '',
    fullLength: '', expressLength: '', elapsed: 0, started: 0,
    get sequence() {
      if (this.express) return this.expressChapters;
      return this.chapters.flatMap((c, i) => !this.category || c.category === this.category ? [i] : []);
    },
    get step() { return this.sequence.indexOf(this.index); },
    pause() {
      if (this.playing) this.elapsed += performance.now() - this.started;
      clearTimeout(this.timer);
      this.playing = false;
      this.$refs.clock?.getAnimations().forEach(animation => animation.pause());
    },
    destroy() { this.pause(); this.flushPosition(); },
    play() {
      if (this.playing) return this.pause();
      if (this.step === this.sequence.length - 1) this.show(this.sequence[0]);
      this.playing = true;
      this.schedule();
    },
    schedule() {
      clearTimeout(this.timer);
      if (this.step === this.sequence.length - 1) {
        this.playing = false;
        this.elapsed = 0;
        return;
      }
      const duration = this.chapters[this.index].seconds * 1000;
      const remaining = Math.max(0, duration - this.elapsed);
      this.started = performance.now();
      const clock = this.$refs.clock;
      clock.getAnimations().forEach(animation => animation.cancel());
      if (motionEnabled()) {
        clock.animate([{transform: 'scaleX(' + this.elapsed / duration + ')'}, {transform: 'scaleX(1)'}],
          {duration: remaining, fill: 'forwards'});
      }
      this.timer = setTimeout(() => {
        if (document.hidden || document.querySelector('dialog[open]')) return this.pause();
        this.show(this.sequence[this.step + 1], true);
      }, remaining);
    },
    preloadNext() {
      if (navigator.connection?.saveData) return;
      const next = this.sequence.slice(this.step + 1, this.step + 3);
      for (const i of next) {
        if (this.slides[i].dataset.preloaded) continue;
        this.slides[i].dataset.preloaded = 'true';
        // Promote existing images only, keeping large galleries and playlists lazy.
        const images = this.slides[i].querySelectorAll('img[src][loading="lazy"]:not([hidden])');
        for (const image of Array.from(images).slice(0, 3)) {
          image.fetchPriority = 'low';
          image.loading = 'eager';
        }
      }
    },
    startExpress() {
      this.$refs.chapters.close();
      this.category = '';
      this.express = true;
      this.show(this.expressChapters[1]);
    },
    choose(position, category = '') {
      this.$refs.chapters.close();
      this.express = false;
      this.category = category;
      this.show(position);
      if (category) this.play();
    },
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
    unsaved: null, saving: false, saveTimer: null,
    savePosition() {
      this.unsaved = this.index;
      try { localStorage.setItem(this.storageKey, String(this.index)); } catch {}
      clearTimeout(this.saveTimer);
      this.saveTimer = setTimeout(() => this.flushPosition(), 400);
    },
    async flushPosition() {
      clearTimeout(this.saveTimer);
      this.saveTimer = null;
      if (this.unsaved === null || this.saving) return;
      const index = this.unsaved;
      const {endpoint, revision, token} = this.story.dataset;
      const body = new URLSearchParams({revision, count: this.slides.length, index});
      this.saving = true;
      try {
        const response = await fetch(endpoint, {
          method: 'POST', headers: {'X-CSRFToken': token}, body, keepalive: true
        });
        // A login redirect or server error must not discard offline progress.
        if (response.status === 204 && this.unsaved === index) {
          this.unsaved = null;
          if (localStorage.getItem(this.storageKey) === String(index)) localStorage.removeItem(this.storageKey);
        }
      } catch { /* Retry on reconnect, navigation or the next visit. */ }
      finally {
        this.saving = false;
        if (this.unsaved !== null && this.unsaved !== index && !this.saveTimer) this.flushPosition();
      }
    },
    heading(slide) {
      return slide.querySelector('h1,h2').textContent.trim();
    },
    show(position, automatic = false) {
      if (!automatic) this.pause();
      if (!Number.isInteger(position) || position < 0 || position >= this.slides.length) return;
      const changed = this.index !== position;
      const current = this.slides[position];
      this.story.dataset.transition = this.slides[this.index].dataset.wrappedSlide === current.dataset.wrappedSlide
        ? 'chapter' : 'category';
      const restoreFocus = this.story.contains(document.activeElement);
      this.story.style.setProperty('--arrival', position < this.index ? '-1rem' : '1rem');
      this.index = position;
      if (this.step < 0) this.category = '';
      if (changed) {
        this.elapsed = 0;
        this.$refs.clock.getAnimations().forEach(animation => animation.cancel());
      }
      if (automatic) this.schedule();
      if (this.presenting) this.story.scrollTop = 0;
      this.slides.forEach((slide, i) => { slide.hidden = i !== position; });
      this.preloadNext();
      lightScene(current);
      countUp(this.slides[position]);
      celebrate(current);
      if (!changed) return;
      if (this.storageKey && !this.express && position !== 0) {
        this.savePosition();
        this.resume = position > 0 && position < this.slides.length - 1 ? position : null;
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
      if (event.code === 'Space' && !event.target.closest('button,a,summary') && !event.repeat) {
        event.preventDefault();
        this.play();
        return;
      }
      const positions = { ArrowLeft: this.sequence[this.step - 1], ArrowRight: this.sequence[this.step + 1],
        Home: this.sequence[0], End: this.sequence.at(-1) };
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
        this.show(this.sequence[this.step + (dx < 0 ? 1 : -1)]);
      }
    }
  })));
})();
