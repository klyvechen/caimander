for (const player of document.querySelectorAll('.xq-player')) {
  const frames = player.querySelectorAll('.xq-frame');
  const bar = player.querySelector('.xq-buttons');
  let at = 0;
  const show = step => {
    frames[at].hidden = true;
    at = Math.max(0, Math.min(frames.length - 1, step));
    frames[at].hidden = false;
  };
  frames.forEach(frame => { frame.hidden = true; });
  frames[0].hidden = false;
  bar.hidden = false;
  bar.addEventListener('click', event => {
    const step = { first: 0, prev: at - 1, next: at + 1, last: frames.length - 1 }[event.target.dataset.step];
    if (step !== undefined) show(step);
  });
}
