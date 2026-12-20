document.addEventListener("DOMContentLoaded", function () {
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
  const numberFormat = new Intl.NumberFormat(document.documentElement.lang);
  const percentFormat = new Intl.NumberFormat(document.documentElement.lang, {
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
    labels.forEach((label, index) => {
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
    series.backgroundColor = accent;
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
