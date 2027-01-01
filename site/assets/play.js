// The board to play on. The rules and the program are in xiangqi.js; the program thinks in a Web Worker made from that file.
// All words come from the page, and everything is written with textContent.
(() => {
  'use strict';
  const X = Xiangqi, root = document.querySelector('.xqp');
  if (!root) return;
  const say = {};
  for (const item of root.querySelectorAll('[data-k]')) say[item.dataset.k] = item.textContent;
  const english = document.documentElement.lang === 'en';
  // the pieces' characters come from the page, so the Simplified page shows and says Simplified ones
  const words = english ? null : { red: say.redPieces, black: say.blackPieces, op: say.op, front: say.front, rear: say.rear };
  const GLYPHS = { 1: say.redPieces, '-1': say.blackPieces };
  const part = name => root.querySelector('.xqp-' + name);
  const board = part('cells'), status = part('status'), log = part('log');

  // The opponent: ask(moves, level) gives a move or fails, stop() drops the question. Another kind fits here.
  const opponent = (() => {
    let worker = null;
    const stop = () => { if (worker) worker.terminate(); worker = null; };
    return {
      stop,
      ask: (moves, level) => new Promise((resolve, reject) => {
        worker = worker || new Worker(X.src);
        const limit = setTimeout(() => reject(new Error('timeout')), 20000);
        worker.onmessage = event => { clearTimeout(limit); resolve(event.data); };
        worker.onerror = event => { clearTimeout(limit); reject(event); };
        worker.postMessage({ moves, level });
      }),
    };
  })();

  let moves = [], names = [], game = X.replay([]), human = 1, selected = -1, asking = 0, failed = false, focus = 0, resumed = false;

  // The game against the program is kept in this browser, so that leaving the page does not end it. Never beside another
  // opponent.
  const KEEP = window.XiangqiOpponent ? null : 'caimander.xiangqi';
  function keep() {
    // a browser may refuse to store (private window, storage off or full): the game goes on without being kept
    try { if (KEEP) localStorage.setItem(KEEP, JSON.stringify({ moves, side: human, level: part('level').value })); } catch {}
  }

  const cells = Array.from({ length: 90 }, (_, i) => {
    const cell = document.createElement('button');
    cell.type = 'button';
    cell.append(document.createElement('span'));
    cell.addEventListener('click', () => press(i));
    cell.addEventListener('focus', () => rove(i));
    board.append(cell);
    return cell;
  });
  // where the i-th cell of the grid (top left first) is on the board, seen from the side the person plays
  const at = i => human > 0 ? (9 - Math.floor(i / 9)) * 9 + i % 9 : Math.floor(i / 9) * 9 + 8 - i % 9;

  function rove(i) {
    cells[focus].tabIndex = -1;
    focus = i;
    cells[focus].tabIndex = 0;
  }

  board.addEventListener('keydown', event => {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (event.key === 'Escape' && selected >= 0) { selected = -1; draw(); }
    if (!step) return;
    event.preventDefault();
    const x = Math.max(0, Math.min(8, focus % 9 + step[0])), y = Math.max(0, Math.min(9, Math.floor(focus / 9) + step[1]));
    cells[y * 9 + x].focus();
  });

  const mine = () => !game.over && game.pos.side === human;
  const targets = () => selected < 0 ? [] : game.legal.filter(m => X.square(m) === selected).map(m => m.slice(2));

  function press(i) {
    rove(i);
    if (!mine()) return;
    const sq = at(i);
    if (targets().includes(X.name(sq))) { resumed = false; play(X.name(selected) + X.name(sq)); reply(); return; }
    selected = sq !== selected && game.legal.some(m => X.square(m) === sq) ? sq : -1;
    draw();
  }

  // the move as it is written and, in English, as it is said
  function write(pos, move) {
    const written = X.notation(pos, move, words);
    const piece = Math.abs(pos.board[X.square(move)]);
    names.push({ side: pos.side, written, spoken: english ? say['n' + piece] + ' ' + move.slice(0, 2) + ' ' + say.to + ' ' + move.slice(2) + ' (' + written + ')' : written });
  }

  function play(move) {
    write(game.pos, move);
    moves.push(move);
    game = X.replay(moves);
    selected = -1;
    keep();
  }

  async function reply() {
    failed = false;
    draw();
    if (game.over || game.pos.side === human) return;
    const id = ++asking, began = Date.now();
    try {
      const move = await opponent.ask(moves.slice(), root.querySelector('.xqp-level').value);
      await new Promise(done => setTimeout(done, Math.max(0, 400 - (Date.now() - began))));   // long enough to be seen
      if (id !== asking) return;
      play(move);
    } catch {
      if (id !== asking) return;
      opponent.stop();
      failed = true;
    }
    draw();
  }

  function tell() {
    return (resumed ? say.resumed : '') + news();
  }

  function news() {
    const last = names[names.length - 1];
    const moved = last ? (last.side === human ? say.youMoved : say.programMoved) + ' ' + last.spoken + say.stop : '';
    if (game.over) {
      const { winner, why } = game.over;
      return moved + (winner ? (winner === human ? say.won : say.lost) : say.draw) + say[why];
    }
    if (failed) return moved + say.failed;
    if (game.pos.side !== human) return moved + say.thinking;
    return moved + (game.check ? say.check : '') + say.yours;
  }

  function draw() {
    const to = targets(), last = moves[moves.length - 1] || '';
    cells.forEach((cell, i) => {
      const sq = at(i), name = X.name(sq), p = game.pos.board[sq], side = Math.sign(p);
      const span = cell.firstChild;
      span.textContent = p ? GLYPHS[side][Math.abs(p) - 1] : '';
      span.className = p ? (side > 0 ? 'w' : 'k') : '';
      cell.className = [sq === selected && 'sel', to.includes(name) && 'to',
        (name === last.slice(0, 2) || name === last.slice(2)) && 'last',
        game.check && Math.abs(p) === 1 && side === game.pos.side && 'checked'].filter(Boolean).join(' ');
      const what = !p ? say.empty : english ? say[side > 0 ? 'red' : 'black'] + ' ' + say['n' + Math.abs(p)] : say[side > 0 ? 'red' : 'black'] + span.textContent;
      cell.setAttribute('aria-label', what + ' ' + name + (sq === selected ? say.picked : '') + (to.includes(name) ? say.can : ''));
    });
    status.textContent = tell();
    log.replaceChildren(...names.map(n => {
      const item = document.createElement('li');
      item.textContent = say[n.side > 0 ? 'red' : 'black'] + ' ' + n.written;
      return item;
    }));
    log.scrollTop = log.scrollHeight;
    part('undo').disabled = moves.length < (human > 0 ? 1 : 2);
    part('retry').hidden = !failed;
  }

  function drop() {                       // forget a question that is still open
    asking++;
    opponent.stop();
  }

  function start() {
    drop();
    resumed = false;
    moves = [];
    names = [];
    game = X.replay([]);
    selected = -1;
    human = Number(part('side').value);
    keep();
    rove(85);                             // the person's own general
    reply();
  }

  // the game this browser kept, if it still holds; else a new one
  function resume() {
    let kept = null;
    names = [];
    try { if (KEEP) kept = X.restore(localStorage.getItem(KEEP), write); } catch {}
    if (!kept) { start(); return; }
    ({ moves, side: human, game } = kept);
    part('side').value = String(human);
    part('level').value = kept.level;
    resumed = moves.length > 0;
    rove(85);
    reply();
  }

  part('new').addEventListener('click', start);
  // once the person has moved, another side waits for "new game": a change of the list must not throw a game away
  part('side').addEventListener('change', () => {
    if (moves.length < (human > 0 ? 1 : 2)) start();
    else status.textContent = Number(part('side').value) === human ? tell() : say.later;
  });
  part('retry').addEventListener('click', reply);
  part('undo').addEventListener('click', () => {
    drop();
    resumed = false;
    do { moves.pop(); names.pop(); } while (moves.length && (moves.length % 2 ? -1 : 1) !== human);
    game = X.replay(moves);
    selected = -1;
    keep();
    reply();
  });
  part('level').addEventListener('change', keep);
  // A phone may freeze the page while the program thinks, and its time limit then runs out: back on the screen, ask anew.
  // Only the program, which costs nothing to ask again.
  document.addEventListener('visibilitychange', () => {
    if (KEEP && !document.hidden && !game.over && game.pos.side !== human) { drop(); reply(); }
  });
  cells.forEach(cell => { cell.tabIndex = -1; });
  root.hidden = false;
  resume();
})();
