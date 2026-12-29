for (const player of document.querySelectorAll('.xq-player')) {
  const frames = player.querySelectorAll('.xq-frame');
  const bar = player.querySelector('.xq-buttons');
  // what was said at the shown move: a copy of its entry in the full record below, without its heading and id
  const note = document.createElement('div');
  note.className = 'plies xq-note';
  note.setAttribute('role', 'region');          // findable by landmark; not live, so a step does not read all of it out
  note.setAttribute('aria-label', player.dataset.note);
  note.hidden = true;
  player.append(note);
  let at = 0;
  const show = step => {
    frames[at].hidden = true;
    at = Math.max(0, Math.min(frames.length - 1, step));
    frames[at].hidden = false;
    const move = document.getElementById('m' + at);
    note.hidden = !move;
    note.replaceChildren(...(move ? [...move.cloneNode(true).children].slice(1) : []));
  };
  frames.forEach(frame => { frame.hidden = true; });
  frames[0].hidden = false;
  bar.hidden = false;
  bar.addEventListener('click', event => {
    const step = { first: 0, prev: at - 1, next: at + 1, last: frames.length - 1 }[event.target.dataset.step];
    if (step !== undefined) show(step);
  });
}
