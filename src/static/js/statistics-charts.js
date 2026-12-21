function setupStatisticsGroups() {
  const groups = document.querySelectorAll(
    '.stats-overview, .stats-insights > section, #music, #music .music-block, ' +
    '.stats-wrapped, #activity-history, #breakdown, .stats-breakdown > section, #media-timeline'
  );
  for (const group of groups) {
    const header = group.firstElementChild;
    const heading = header.matches('h2,h3') ? header : header.querySelector('h2,h3');
    if (!heading) continue;

    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'stats-toggle';
    toggle.setAttribute('aria-label', heading.textContent.trim());
    toggle.setAttribute('aria-expanded', 'true');
    header.classList.add('stats-group-header');
    header.append(toggle);
    toggle.addEventListener('click', () => {
      const collapsed = group.classList.toggle('stats-collapsed');
      toggle.setAttribute('aria-expanded', String(!collapsed));
    });
    header.addEventListener('click', event => {
      if (!event.target.closest('button,a,select,input,label,[role="group"],[role="radiogroup"]')) {
        toggle.click();
      }
    });
  }

  // In-page shortcuts should reveal their target even after it was folded.
  document.querySelectorAll('.stats-period a[href^="#"]').forEach(link => {
    link.addEventListener('click', () => {
      const group = document.getElementById(link.hash.slice(1));
      group?.querySelector(':scope > .stats-group-header > .stats-toggle[aria-expanded="false"]')?.click();
    });
  });
}

document.addEventListener("DOMContentLoaded", function () {
  setupStatisticsGroups();
  const root = document.documentElement;
  const light = root.dataset.theme === 'light';
  const textColor = light ? '#48536a' : '#cdd2e1';
  const gridColor = light ? '#17234118' : '#ffffff14';
  const accent = getComputedStyle(document.querySelector('.stats-period a')).color;
  const animate = root.dataset.motion !== 'off' && !matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (animate) Chart.defaults.animation.duration = 350;
  else Chart.defaults.animation = false;
  const calendar = document.querySelector('.calendar-scroll');
  const summary = document.getElementById('day-summary');
  const days = [...calendar.querySelectorAll('[data-day]')];
  if (days.length) {
    calendar.scrollLeft = calendar.scrollWidth;
    const hint = summary.textContent;
    days.forEach((day, index) => {
      day.tabIndex = index === days.length - 1 ? 0 : -1;
      const describe = () => { summary.textContent = day.getAttribute('aria-label'); };
      day.onfocus = describe;
      day.onblur = () => { summary.textContent = hint; };
      if (matchMedia('(hover: hover)').matches) {
        day.onmouseenter = describe;
        day.onmouseleave = day.onblur;
      }
      day.onkeydown = event => {
        const offset = {ArrowLeft:-7, ArrowRight:7, ArrowUp:-1, ArrowDown:1}[event.key];
        if (!offset) return;
        event.preventDefault();
        const next = days[index + offset];
        if (!next) return;
        day.tabIndex = -1;
        next.tabIndex = 0;
        next.focus();
      };
    });
  }
  const ranking = document.getElementById('ranking-type');
  if (ranking) {
    const groups = [...document.querySelectorAll('.statistics-ranking-groups > section')];
    for (const group of groups) {
      const heading = group.querySelector('h3');
      ranking.add(new Option(heading.textContent, heading.id));
    }
    const compact = window.matchMedia('(display-mode: standalone), (max-width: 40rem)');
    const youtube = groups.findIndex(group => group.querySelector('#top-youtube-channels'));
    ranking.selectedIndex = Math.max(0, youtube);
    function selectRanking() {
      const single = compact.matches || navigator.standalone === true;
      ranking.hidden = !single || groups.length < 2;
      groups.forEach((group, index) => {
        group.hidden = single && index !== ranking.selectedIndex;
      });
    }
    compact.addEventListener('change', selectRanking);
    ranking.addEventListener('change', selectRanking);
    window.addEventListener('pageshow', selectRanking);
    selectRanking();
  }

  const filter = document.getElementById('timeline-type');
  const results = document.getElementById('timeline-results');
  if (results) {
    const timeline = document.getElementById('media-timeline');
    const music = timeline.querySelector('.timeline-music');
    const loading = document.getElementById('timeline-loading');
    const error = document.getElementById('timeline-error');
    let pending;
    let observer;
    let requestedPage = 1;
    filter.hidden = filter.options.length <= 2;

    async function loadPage(page, navigate = false) {
      observer?.disconnect();
      pending?.abort();
      requestedPage = page;
      const kind = filter.value;
      if (music) {
        music.hidden = Boolean(kind && kind !== 'music');
        if (kind === 'music') music.open = true;
      }
      error.hidden = true;
      results.hidden = true;
      loading.hidden = kind === 'music';
      results.setAttribute('aria-busy', String(!loading.hidden));
      if (loading.hidden) return;
      if (navigate) {
        timeline.focus({preventScroll: true});
        timeline.scrollIntoView({block: 'start'});
      }
      const controller = new AbortController();
      pending = controller;
      const url = new URL(results.dataset.url, location.href);
      url.searchParams.set('kind', kind);
      url.searchParams.set('page', page);
      try {
        const response = await fetch(url, {signal: controller.signal, redirect: 'error'});
        if (!response.ok) throw new Error('Timeline unavailable');
        const html = await response.text();
        if (controller.signal.aborted) return;
        results.innerHTML = html;
        results.hidden = false;
      } catch {
        if (!controller.signal.aborted) error.hidden = false;
      } finally {
        if (!controller.signal.aborted) {
          loading.hidden = true;
          results.setAttribute('aria-busy', 'false');
        }
      }
    }

    filter.addEventListener('change', () => loadPage(1));
    results.addEventListener('click', event => {
      const button = event.target.closest('button[data-page]');
      if (button) loadPage(Number(button.dataset.page), true);
    });
    error.querySelector('button').addEventListener('click', () => loadPage(requestedPage));
    if (filter.value) {
      loadPage(1);
    } else if (results.hasAttribute('data-deferred')) {
      if ('IntersectionObserver' in window) {
        observer = new IntersectionObserver(entries => {
          if (entries.some(entry => entry.isIntersecting)) loadPage(1);
        }, {rootMargin:'500px'});
        observer.observe(timeline);
      } else {
        loadPage(1);
      }
    }
  }

  const numberFormat = new Intl.NumberFormat(document.documentElement.lang || 'en');
  const percentFormat = new Intl.NumberFormat(document.documentElement.lang || 'en', {
    style: "percent",
    maximumFractionDigits: 1,
  });

  function formatDuration(totalMinutes) {
    const hours = Math.floor(totalMinutes / 60);
    const minutes = totalMinutes % 60;
    if (!hours) return `${minutes} min`;
    return minutes ? `${numberFormat.format(hours)} h ${minutes} min` : `${numberFormat.format(hours)} h`;
  }

  function readChartData(id) {
    return JSON.parse(document.getElementById(id).textContent);
  }

  function renderDistribution(listId, dataId, formatValue, showShare = false) {
    const list = document.getElementById(listId);
    if (!list) return;

    const { labels, datasets: [series] } = readChartData(dataId);
    const total = series.data.reduce((sum, value) => sum + value, 0);
    const strip = document.createElement('div');
    strip.className = 'distribution-strip';
    strip.setAttribute('aria-hidden', 'true');
    list.before(strip);
    const order = labels.map((_, i) => i).sort((a, b) => series.data[b] - series.data[a]);
    order.forEach(index => {
      const label = labels[index];
      const value = series.data[index];
      const share = total ? value / total : 0;
      const row = document.createElement("li");
      row.className = "statistics-bar-row";

      const name = document.createElement("span");
      name.textContent = showShare ? `${label} (${percentFormat.format(share)})` : label;

      const amount = document.createElement("span");
      amount.className = "statistics-bar-value";
      amount.textContent = formatValue(value);

      const track = document.createElement("span");
      track.className = "statistics-bar-track";
      track.setAttribute("aria-hidden", "true");

      const fill = document.createElement("span");
      fill.className = "statistics-bar-fill";
      fill.style.width = `${share * 100}%`;
      fill.style.backgroundColor = series.backgroundColor[index];

      if (share) strip.append(fill.cloneNode());
      track.append(fill);
      row.append(name, amount, track);
      list.append(row);
    });
  }

  renderDistribution("media-type-bars", "media_type_distribution", (count) =>
    `${numberFormat.format(count)} ${count === 1 ? "item" : "items"}`
  );
  renderDistribution("watch-time-bars", "watch_time_distribution", formatDuration, true);

  const statusChart = document.getElementById("statusStackedChart");
  if (statusChart) {
    const data = readChartData("status_distribution");
    data.datasets = data.datasets.filter((series) => series.data.some((value) => value > 0));

    new Chart(statusChart, {
      type: "bar",
      data,
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        datasets: {
          bar: { borderRadius: 4, maxBarThickness: 20 },
        },
        scales: {
          x: {
            stacked: true,
            beginAtZero: true,
            border: { display: false },
            grid: { color: gridColor, drawTicks: false },
            ticks: { color: textColor, precision: 0, padding: 8, maxTicksLimit: 6 },
          },
          y: {
            stacked: true,
            border: { display: false },
            grid: { display: false },
            ticks: { color: textColor, padding: 8, autoSkip: false },
          },
        },
        interaction: { mode: "index", axis: "y", intersect: false },
        plugins: {
          legend: {
            position: "bottom",
            labels: {
              color: textColor,
              usePointStyle: true,
              pointStyle: "rectRounded",
              padding: 12,
              boxWidth: 10,
            },
          },
          tooltip: {
            filter: (item) => item.parsed.x > 0,
            callbacks: {
              footer(items) {
                if (items.length > 1) {
                  const total = items.reduce((sum, item) => sum + item.parsed.x, 0);
                  return `Total: ${numberFormat.format(total)}`;
                }
                return "";
              },
            },
          },
        },
      },
    });
  }

  const watchTimeChart = document.getElementById("watchTimeChart");
  if (watchTimeChart) {
    const data = readChartData("watch_time_timeseries");
    const fewPeriods = data.labels.length <= 7;

    const trend = watchTimeChart.closest('.stats-trend');
    const metrics = trend.querySelector('[role="radiogroup"]');
    const total = trend.querySelector('.trend-total');
    const series = data.datasets[0];
    series.backgroundColor = ({chart}) => {
      const area = chart.chartArea;
      if (!area) return accent;
      const gradient = chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
      gradient.addColorStop(0, time ? accent : light ? '#007d83' : '#67e6ce');
      gradient.addColorStop(1, time ? light ? '#7756df' : '#7864e8' : '#368cc8');
      return gradient;
    };
    const durations = series.data;
    const selectedTime = () => metrics.querySelector(':checked').value === 'time';
    const formatActivities = n => numberFormat.format(n) + (n === 1 ? ' activity' : ' activities');
    let time = selectedTime();
    function selectSeries() {
      series.data = time ? durations : data.activities;
      series.label = time ? 'Time' : 'Activities';
      const sum = series.data.reduce((acc, value) => acc + value, 0);
      total.textContent = time ? formatDuration(sum) : formatActivities(sum);
      watchTimeChart.setAttribute('aria-label', series.label + ' over the period: ' + total.textContent);
    }
    selectSeries();
    const format = value => time ? formatDuration(value) : numberFormat.format(value);
    const chart = new Chart(watchTimeChart, {
      type: "bar",
      data,
      options: {
        // Keep the canvas in sync with the metric even during hover or rapid toggles.
        animation: false,
        responsive: true,
        maintainAspectRatio: false,
        datasets: {
          bar: {
            borderRadius: 5,
            maxBarThickness: 28,
            barPercentage: fewPeriods ? 0.65 : 0.8,
            categoryPercentage: fewPeriods ? 0.5 : 0.8,
          },
        },
        interaction: { mode: "index", axis: "x", intersect: false },
        scales: {
          x: {
            border: { display: false },
            grid: { display: false },
            ticks: {
              color: textColor,
              maxRotation: 0,
              maxTicksLimit: watchTimeChart.parentElement.clientWidth < 400 ? 4 : 6,
              callback(index) {
                const value = this.getLabelForValue(index);
                const date = new Date(value.length === 7 ? value + "-01T12:00" : value + "T12:00");
                return date.toLocaleDateString("en", data.group === "month"
                  ? {month:"short", year:"2-digit"} : {month:"short", day:"numeric"});
              },
            },
          },
          y: {
            beginAtZero: true,
            border: { display: false },
            grid: { color: gridColor, drawTicks: false },
            ticks: { color: textColor, padding: 8, precision: 0, maxTicksLimit: 6, callback: format },
          },
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: item => time ? formatDuration(item.raw) : formatActivities(item.raw),
              afterLabel: item => time
                ? formatActivities(data.activities[item.dataIndex])
                : formatDuration(durations[item.dataIndex]),
            },
          },
        },
      },
    });
    function syncMetric() {
      if (time === selectedTime()) return;
      time = selectedTime();
      selectSeries();
      chart.update('none');
    }
    metrics.addEventListener('change', syncMetric);
    window.addEventListener('pageshow', syncMetric);
    window.addEventListener('popstate', () => setTimeout(syncMetric, 0));
  }
});
