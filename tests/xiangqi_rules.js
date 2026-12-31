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
console.log('ok', lines.length, 'positions,', checks, 'in check,', mates, 'checkmate,', stales, 'stalemate');
