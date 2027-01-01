// Run by tests/test_xiangqi_play.py: the rules of site/assets/xiangqi.js against tests/data/xiangqi-positions.txt, known
// move counts from the start, the end of a game, and that the program's moves are legal and quick.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const X = require(path.join(__dirname, '..', 'site', 'assets', 'xiangqi.js'));

const lines = fs.readFileSync(path.join(__dirname, 'data', 'xiangqi-positions.txt'), 'ascii').trim().split('\n').filter(line => line[0] !== '#');
assert(lines.length >= 2200, 'positions');
let checks = 0, mates = 0, stales = 0;
for (const line of lines) {
  const [fen, moves, check] = line.split('|');
  const pos = X.parse(fen);
  assert.strictEqual(X.legal(pos).map(X.text).sort().join(''), moves, fen);
  assert.strictEqual(X.check(pos) ? '1' : '0', check, fen);
  assert.strictEqual(X.placement(pos.board), fen.split(' ')[0]);
  checks += Number(check);
  mates += !moves && check === '1' ? 1 : 0;
  stales += !moves && check === '0' ? 1 : 0;
  if (!moves) assert.strictEqual(X.replay([], fen).over.why, check === '1' ? 'mate' : 'stale', fen);
}

const count = (pos, depth) => depth === 0 ? 1 : X.legal(pos).reduce((n, move) => {
  const board = pos.board.slice();
  board[move & 127] = board[move >> 7];
  board[move >> 7] = 0;
  return n + count({ board, side: -pos.side }, depth - 1);
}, 0);
assert.deepStrictEqual([1, 2, 3].map(d => count(X.parse(X.START), d)), [44, 1920, 79666]);

// the end of a game
const shuffle = ['b0c2', 'b9c7', 'c2b0', 'c7b9'];
assert.strictEqual(X.replay(shuffle).over, null, 'a position seen twice goes on');
assert.deepStrictEqual(X.replay([...shuffle, ...shuffle]).over, { winner: 0, why: 'repeat' });
const rooks = '3k5/R8/9/9/9/9/9/9/9/1R2K4 w';
assert.strictEqual(X.replay([], rooks).over, null);
assert.deepStrictEqual(X.replay(['b0b9'], rooks).over, { winner: 1, why: 'mate' });
assert.deepStrictEqual(X.replay(['a0a8'], '3k5/9/9/9/9/9/9/9/9/R3K4 w').over, { winner: 1, why: 'stale' }, 'no move left loses');
assert.throws(() => X.replay(['h2h9x']));
assert.throws(() => X.replay(['a0a5']));

// a game kept in the browser: taken back only when every part of it holds
const kept = (moves, side = 1, level = 'normal') => JSON.stringify({ moves, side, level });
const back = X.restore(kept(['h2e2', 'h9g7'], -1, 'easy'));
assert.deepStrictEqual([back.moves, back.side, back.level, back.game.pos.side], [['h2e2', 'h9g7'], -1, 'easy', 1]);
assert.deepStrictEqual(X.restore(kept([])).moves, []);
assert.strictEqual(X.restore(kept([...shuffle, ...shuffle])).moves.length, 8, 'a finished game comes back');
for (const bad of [null, undefined, 7, '', 'x', 'null', '[]', '{}', '{"moves":"h2e2","side":1,"level":"easy"}',
  kept(['a0a5']), kept(['h2e2', 'h2e2']), kept([1]), kept([null]), kept(['h2e2'], 2), kept(['h2e2'], '1'), kept([], 1, 'hard'),
  kept([...shuffle, ...shuffle, 'b0c2']), kept([...shuffle, ...shuffle, ...shuffle]), kept([]) + ' '.repeat(30000)]) {
  assert.strictEqual(X.restore(bad), null, String(bad).slice(0, 80));
}
const written = [];
X.replay(['h2e2', 'h9g7'], X.START, (pos, move) => written.push(X.notation(pos, move)));
assert.deepStrictEqual(written, ['C2=5', 'H8+7']);

// notation, as in the articles (caimander/hub/game.py)
const zh = { red: '帥仕相馬車炮兵', black: '將士象馬車炮卒', op: '進退平', front: '前', rear: '後' };
assert.strictEqual(X.notation(X.parse(X.START), 'h2e2', zh), '炮二平五');
assert.strictEqual(X.notation(X.parse(X.START), 'h2e2'), 'C2=5');
assert.strictEqual(X.notation(X.replay(['h2e2']).pos, 'h9g7', zh), '馬８進７');

// the program: a legal move at both levels, within its time, and it takes a rook that is free
for (const level of ['easy', 'normal']) {
  const began = Date.now();
  const move = X.choose(['h2e2'], level);
  assert(X.replay(['h2e2']).legal.includes(move), level);
  assert(Date.now() - began < 2000, level + ' took ' + (Date.now() - began) + ' ms');
}
assert.strictEqual(X.choose([], 'normal', { random: () => 0, time: 300 }).length, 4);
assert(mates >= 100 && stales >= 100, 'ends');
// how well it plays. Chance and time are given, so these runs are the same every time: a "tick" is one look at the clock
const seeded = s => () => (s = (s * 48271) % 2147483647) / 2147483647;
const play = (moves, level, random, fen) => {
  let ticks = 0;
  return X.choose(moves, level, { random, fen, time: 60, now: () => ++ticks });
};
const isMate = (fen, move) => (X.replay([move], fen).over || {}).why === 'mate';
const allowsMate = (fen, move) => X.replay([move], fen).legal.some(reply => (X.replay([move, reply], fen).over || {}).why === 'mate');

for (const [fen, move] of [['4k4/9/9/9/9/r8/9/9/9/R2K5 w', 'a0a4'],                 // a rook for nothing
  ['4k4/9/9/9/9/r8/9/P8/9/C2K5 w', 'a0a4'],                                        // over a screen
  ['4k4/9/9/9/9/9/9/1r7/9/N2K5 w', 'a0b2']]) {                                     // with the horse
  assert.strictEqual(play([], 'normal', seeded(1), fen), move, fen);
}
let mated = 0, warded = 0;
for (const line of lines) {
  if (mated >= 20 && warded >= 20) break;
  const fen = line.split('|')[0];
  const legal = X.replay([], fen).legal;
  if (!legal.length) continue;
  const winning = legal.filter(move => isMate(fen, move));
  if (winning.length) {
    if (mated < 20) { mated++; assert(winning.includes(play([], 'normal', seeded(mated), fen)), 'mate in one: ' + fen); }
  } else if (warded < 20) {
    const bad = legal.filter(move => allowsMate(fen, move));
    if (bad.length && bad.length < legal.length) { warded++; assert(!bad.includes(play([], 'normal', seeded(warded), fen)), 'walks into mate: ' + fen); }
  }
}
assert(mated >= 10 && warded >= 10, 'mates in the positions: ' + mated + ', ' + warded);

// "normal" against "easy", both colours; a game past 160 half-moves goes to whoever has a rook's worth more
const tally = { win: 0, loss: 0, draw: 0 };
for (let game = 0; game < 8; game++) {
  const random = seeded(game + 1), moves = [], red = game % 2 === 0;
  let state = X.replay(moves);
  while (!state.over && moves.length < 160) {
    moves.push(play(moves, (state.pos.side > 0) === red ? 'normal' : 'easy', random));
    state = X.replay(moves);
  }
  const material = [...state.pos.board].reduce((n, p) => n + Math.sign(p) * [0, 0, 2, 2, 4, 9, 4.5, 1][Math.abs(p)], 0);
  const winner = state.over ? state.over.winner : Math.abs(material) >= 9 ? Math.sign(material) : 0;
  tally[!winner ? 'draw' : (winner > 0) === red ? 'win' : 'loss']++;
}
assert(tally.win >= 6 && tally.loss === 0, 'normal against easy: ' + JSON.stringify(tally));
console.log('normal against easy', JSON.stringify(tally), 'mates played', mated, 'mates avoided', warded);

console.log('ok', lines.length, 'positions,', checks, 'in check,', mates, 'checkmate,', stales, 'stalemate');
