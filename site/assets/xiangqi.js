// The rules of xiangqi and a small program to play against. Written for this site; no code from another project.
// Loaded three ways: by the page (for the rules), by a Web Worker (to choose a move) and by node (the tests).
// A square is rank * 9 + file, rank 0 on red's side; red pieces are positive numbers, black negative.
const Xiangqi = (() => {
  'use strict';
  const src = typeof document !== 'undefined' && document.currentScript ? document.currentScript.src : '';
  const START = 'rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR w';
  const KING = 1, ADVISOR = 2, ELEPHANT = 3, HORSE = 4, ROOK = 5, CANNON = 6, PAWN = 7;
  const LETTERS = ' KABNRCP';
  const LINES = [[1, 0], [-1, 0], [0, 1], [0, -1]], DIAGONALS = [[1, 1], [1, -1], [-1, 1], [-1, -1]];
  const JUMPS = [[1, 2], [-1, 2], [1, -2], [-1, -2], [2, 1], [-2, 1], [2, -1], [-2, -1]];
  const QUIET_LIMIT = 120;                       // half-moves without a capture: 60 by each side

  const on = (f, r) => f >= 0 && f < 9 && r >= 0 && r < 10;
  const own = (side, r) => side > 0 ? r <= 4 : r >= 5;                    // this side's half of the river
  const palace = (side, f, r) => f >= 3 && f <= 5 && (side > 0 ? r >= 0 && r <= 2 : r >= 7 && r <= 9);
  const square = name => 'abcdefghi'.indexOf(name[0]) + 9 * Number(name[1]);
  const name = sq => 'abcdefghi'[sq % 9] + Math.floor(sq / 9);
  const text = move => name(move >> 7) + name(move & 127);

  function parse(fen) {
    const [rows, turn] = fen.split(' ');
    const board = new Int8Array(90);
    rows.split('/').forEach((row, i) => {
      let f = 0;
      for (const c of row) {
        if (c >= '1' && c <= '9') { f += Number(c); continue; }
        board[(9 - i) * 9 + f++] = LETTERS.indexOf(c.toUpperCase()) * (c === c.toUpperCase() ? 1 : -1);
      }
    });
    return { board, side: turn === 'b' ? -1 : 1 };
  }

  function placement(board) {
    const rows = [];
    for (let r = 9; r >= 0; r--) {
      let row = '', empty = 0;
      for (let f = 0; f < 9; f++) {
        const p = board[r * 9 + f];
        if (!p) { empty++; continue; }
        if (empty) row += empty;
        empty = 0;
        row += p > 0 ? LETTERS[p] : LETTERS[-p].toLowerCase();
      }
      rows.push(row + (empty || ''));
    }
    return rows.join('/');
  }

  // Every move the pieces can make, before asking whether it leaves the own king attacked.
  function pseudo(pos, capturesOnly) {
    const { board, side } = pos, out = [];
    let from = 0;
    const add = (f, r) => {
      const to = r * 9 + f, there = board[to] * side;
      if (there < 0 || (there === 0 && !capturesOnly)) out.push(from * 128 + to);
    };
    for (from = 0; from < 90; from++) {
      const piece = board[from] * side;
      if (piece <= 0) continue;
      const f = from % 9, r = (from - f) / 9;
      if (piece === KING) {
        for (const [df, dr] of LINES) if (palace(side, f + df, r + dr)) add(f + df, r + dr);
      } else if (piece === ADVISOR) {
        for (const [df, dr] of DIAGONALS) if (palace(side, f + df, r + dr)) add(f + df, r + dr);
      } else if (piece === ELEPHANT) {
        for (const [df, dr] of DIAGONALS) {
          const x = f + 2 * df, y = r + 2 * dr;
          if (on(x, y) && own(side, y) && !board[(r + dr) * 9 + f + df]) add(x, y);
        }
      } else if (piece === HORSE) {
        for (const [df, dr] of JUMPS) {
          if (!on(f + df, r + dr)) continue;
          const leg = Math.abs(df) === 2 ? r * 9 + f + df / 2 : (r + dr / 2) * 9 + f;
          if (!board[leg]) add(f + df, r + dr);
        }
      } else if (piece === ROOK || piece === CANNON) {
        for (const [df, dr] of LINES) {
          let x = f + df, y = r + dr;
          for (; on(x, y) && !board[y * 9 + x]; x += df, y += dr) if (!capturesOnly) add(x, y);
          if (!on(x, y)) continue;
          if (piece === ROOK) { add(x, y); continue; }
          for (x += df, y += dr; on(x, y) && !board[y * 9 + x]; x += df, y += dr);      // past the screen
          if (on(x, y)) add(x, y);
        }
      } else {
        if (on(f, r + side)) add(f, r + side);
        if (!own(side, r)) for (const df of [1, -1]) if (on(f + df, r)) add(f + df, r);
      }
    }
    return out;
  }

  // Is the king on `sq` attacked by side `by`? Includes the two kings facing each other. Advisors and elephants never cross.
  function attacked(board, sq, by) {
    const f = sq % 9, r = (sq - f) / 9;
    for (const [df, dr] of LINES) {
      let x = f + df, y = r + dr, steps = 1;
      for (; on(x, y) && !board[y * 9 + x]; x += df, y += dr) steps++;
      if (!on(x, y)) continue;
      const first = board[y * 9 + x] * by;
      if (first === ROOK || (first === KING && df === 0)) return true;
      if (first === PAWN && steps === 1 && (dr === -by || (dr === 0 && !own(by, r)))) return true;
      for (x += df, y += dr; on(x, y) && !board[y * 9 + x]; x += df, y += dr);
      if (on(x, y) && board[y * 9 + x] * by === CANNON) return true;
    }
    for (const [df, dr] of JUMPS) {
      const x = f + df, y = r + dr;
      if (!on(x, y) || board[y * 9 + x] * by !== HORSE) continue;
      const leg = Math.abs(df) === 2 ? y * 9 + x - df / 2 : (y - dr / 2) * 9 + x;
      if (!board[leg]) return true;
    }
    return false;
  }

  const king = pos => pos.board.indexOf(KING * pos.side);
  const check = pos => attacked(pos.board, king(pos), -pos.side);

  function make(pos, move) {
    const from = move >> 7, to = move & 127, taken = pos.board[to];
    pos.board[to] = pos.board[from];
    pos.board[from] = 0;
    pos.side = -pos.side;
    return taken;
  }

  function unmake(pos, move, taken) {
    const from = move >> 7, to = move & 127;
    pos.board[from] = pos.board[to];
    pos.board[to] = taken;
    pos.side = -pos.side;
  }

  // Plays `move` if it leaves the own king safe: returns what was taken, or null with the position as it was.
  function tryMove(pos, move) {
    const taken = make(pos, move);
    if (!attacked(pos.board, pos.board.indexOf(-KING * pos.side), pos.side)) return taken;
    unmake(pos, move, taken);
    return null;
  }

  function legal(pos) {
    return pseudo(pos).filter(move => {
      const taken = tryMove(pos, move);
      if (taken === null) return false;
      unmake(pos, move, taken);
      return true;
    });
  }

  const key = pos => placement(pos.board) + (pos.side > 0 ? ' w' : ' b');

  // The game after `moves` (["h2e2", ...]) from the start; throws on a move that is not legal. `each` sees every
  // position with the move about to be made on it.
  function replay(moves, fen = START, each) {
    const pos = parse(fen), seen = new Map([[key(pos), 1]]);
    let quiet = 0;
    for (const m of moves) {
      if (seen.get(key(pos)) >= 3 || quiet >= QUIET_LIMIT) throw new Error('move after the end ' + m);
      const move = legal(pos).find(x => text(x) === m);
      if (move === undefined) throw new Error('illegal move ' + m);
      if (each) each(pos, m);
      quiet = make(pos, move) ? 0 : quiet + 1;
      seen.set(key(pos), (seen.get(key(pos)) || 0) + 1);
    }
    const list = legal(pos), inCheck = check(pos);
    let over = null;
    if (!list.length) over = { winner: -pos.side, why: inCheck ? 'mate' : 'stale' };          // no move at all loses
    else if (seen.get(key(pos)) >= 3) over = { winner: 0, why: 'repeat' };
    else if (quiet >= QUIET_LIMIT) over = { winner: 0, why: 'quiet' };
    return { pos, seen, over, check: inCheck, legal: over ? [] : list.map(text) };
  }

  // A game kept in the browser comes back as text nobody has checked: {moves, side, level, game} if all of it holds, else
  // null. `each` is replay's. At most 30 captures and 120 moves between two of them: under 3,800 moves, so 30,000 characters.
  function restore(kept, each) {
    try {
      if (typeof kept !== 'string' || kept.length > 30000) return null;
      const { moves, side, level } = JSON.parse(kept);
      if (!Array.isArray(moves) || (side !== 1 && side !== -1) || (level !== 'easy' && level !== 'normal')) return null;
      return { moves, side, level, game: replay(moves, START, each) };
    } catch { return null; }
  }

  // ---- the program ----
  const VALUE = [0, 0, 200, 200, 400, 900, 450, 100];
  const MATE = 100000;

  function evaluate(pos) {
    let score = 0;
    for (let sq = 0; sq < 90; sq++) {
      const p = pos.board[sq];
      if (!p) continue;
      const side = p > 0 ? 1 : -1, piece = p * side, f = sq % 9, r = (sq - f) / 9;
      const ahead = side > 0 ? r : 9 - r, centre = 4 - Math.abs(f - 4);
      let v = VALUE[piece];
      if (piece === PAWN && ahead >= 5) v += 100 + centre * 10 + (ahead < 9 ? (ahead - 5) * 10 : -60);
      else if (piece === HORSE) v += centre * 6 + Math.min(ahead, 7) * 4;
      else if (piece === CANNON) v += centre * 4;
      else if (piece === ROOK) v += ahead * 3 + centre * 2;
      score += side * v;
    }
    return score * pos.side;
  }

  const worth = (pos, move) => {
    const taken = pos.board[move & 127];
    return taken ? 10 * VALUE[Math.abs(taken)] + 10000 - VALUE[Math.abs(pos.board[move >> 7])] : 0;
  };

  function search(pos, depth, alpha, beta, ply, clock) {
    if (++clock.nodes % 512 === 0 && clock.now() > clock.until) throw clock;
    const quiet = depth <= 0;                    // past the depth only captures are followed, so it does not stop mid-exchange
    if (quiet) {
      const stand = evaluate(pos);
      if (stand >= beta || depth < -6) return stand;
      if (stand > alpha) alpha = stand;
    }
    const moves = pseudo(pos, quiet).sort((a, b) => worth(pos, b) - worth(pos, a));
    let any = false;
    for (const move of moves) {
      const taken = tryMove(pos, move);
      if (taken === null) continue;
      any = true;
      const score = -search(pos, depth - 1, -beta, -alpha, ply + 1, clock);
      unmake(pos, move, taken);
      if (score >= beta) return score;
      if (score > alpha) alpha = score;
    }
    return !any && !quiet ? ply - MATE : alpha;
  }

  // The move to play after `moves`. "easy" looks two half-moves ahead and is often careless on purpose; "normal" looks
  // as far as it can in `time` milliseconds.
  function choose(moves, level, { time = 1200, random = Math.random, now = Date.now, fen = START } = {}) {
    const { pos, seen, legal: list } = replay(moves, fen);
    if (!list.length) return null;
    const easy = level === 'easy';
    let order = list.map(m => square(m.slice(0, 2)) * 128 + square(m.slice(2)));
    for (let i = order.length - 1; i > 0; i--) {                     // moves that score the same are played by chance
      const j = Math.floor(random() * (i + 1));
      [order[i], order[j]] = [order[j], order[i]];
    }
    order.sort((a, b) => worth(pos, b) - worth(pos, a));
    const clock = { nodes: 0, now, until: Infinity };
    const start = now();
    let best = order[0];
    for (let depth = 1; depth <= (easy ? 2 : 30); depth++) {
      let top = -Infinity, found = order[0];
      const copy = { board: pos.board.slice(), side: pos.side };     // a search cut short leaves its board half played
      try {
        for (const move of order) {
          const taken = make(copy, move);
          let score;
          if (seen.has(key(copy))) score = 0;                        // a position again: counted as a draw
          // "normal" only asks whether a move beats the best so far: a score that does not is a bound, so nothing
          // may be added to it
          else score = -search(copy, depth - 1, -MATE, easy || top === -Infinity ? MATE : -top, 1, clock);
          unmake(copy, move, taken);
          if (easy) score += random() * 160;
          if (score > top) { top = score; found = move; }
        }
      } catch (stopped) {
        if (stopped !== clock) throw stopped;
        break;
      }
      best = found;
      order = [found, ...order.filter(m => m !== found)];
      if (!easy) clock.until = start + time;                          // the first depth is always finished
      if (top > MATE - 100 || (!easy && now() - start > time / 2)) break;
    }
    return text(best);
  }

  // The usual notation of a move in `pos`: 炮二平五 with `words` {red, black: the pieces in the order KABNRCP, op: [forward,
  // back, across], front, rear}, or WXF (C2=5) without them.
  function notation(pos, move, words) {
    const from = square(move.slice(0, 2)), to = square(move.slice(2)), p = pos.board[from];
    const side = p > 0 ? 1 : -1, piece = p * side, f = from % 9;
    const column = sq => side > 0 ? 9 - sq % 9 : sq % 9 + 1;
    const forward = (Math.floor(to / 9) - Math.floor(from / 9)) * side;
    const op = forward === 0 ? 2 : forward > 0 ? 0 : 1;
    const number = op === 2 || [HORSE, ELEPHANT, ADVISOR].includes(piece) ? column(to) : Math.abs(forward);
    let twin = -1;
    for (let sq = f; sq < 90; sq += 9) if (sq !== from && pos.board[sq] === p) { twin = sq; break; }
    const front = twin < 0 ? null : (from > twin) === (side > 0);
    if (!words) {
      const letter = 'KAEHRCP'[piece - 1];
      const head = front === null ? letter + column(from) : (front ? '+' : '-') + letter;
      return head + '+-='[op] + number;
    }
    const digits = side > 0 ? '一二三四五六七八九' : '１２３４５６７８９';
    const glyph = (side > 0 ? words.red : words.black)[piece - 1];
    const head = front === null ? glyph + digits[column(from) - 1] : (front ? words.front : words.rear) + glyph;
    return head + words.op[op] + digits[number - 1];
  }

  return { src, START, parse, placement, replay, restore, choose, notation, square, name, check, legal, text };
})();

if (typeof module !== 'undefined') module.exports = Xiangqi;
else if (typeof WorkerGlobalScope !== 'undefined' && self instanceof WorkerGlobalScope) {
  onmessage = event => postMessage(Xiangqi.choose(event.data.moves, event.data.level));
}
