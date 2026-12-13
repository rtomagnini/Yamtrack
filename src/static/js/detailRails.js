(() => {
  const track = document.getElementById('recommendations');
  if (!track) return;
  const controls = track.parentElement.querySelector('.rail-controls');
  const [previous, next] = controls.querySelectorAll('button');

  function update() {
    const end = track.scrollWidth - track.clientWidth;
    controls.hidden = end <= 1;
    const atStart = track.scrollLeft <= 1;
    const atEnd = track.scrollLeft >= end - 1;
    // Disabling a focused control would drop keyboard focus onto the page.
    if ((atStart && document.activeElement === previous) || (atEnd && document.activeElement === next))
      track.focus({preventScroll:true});
    previous.disabled = atStart;
    next.disabled = atEnd;
  }

  function move(direction) {
    const first = track.firstElementChild;
    if (!first) return;
    const step = first.offsetWidth + parseFloat(getComputedStyle(track).columnGap);
    const count = Math.max(1, Math.floor(track.clientWidth / step));
    track.scrollBy({left: direction * count * step, behavior: 'auto'});
  }

  previous.onclick = () => move(-1);
  next.onclick = () => move(1);
  track.addEventListener('scroll', update, {passive:true});
  track.addEventListener('keydown', event => {
    if (event.target !== track || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    move(event.key === 'ArrowLeft' ? -1 : 1);
  });
  new ResizeObserver(update).observe(track);
  update();
})();
