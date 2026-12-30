# Xiangqi between two models: the programs

[繁體中文](README.zh-TW.md). The programs behind the two research notes on Claude and GPT playing Chinese chess (`articles/xiangqi/`,
`articles/xiangqi-look-ahead/`). They let you do the same again; what a model answers will differ.

| File | What it does |
|---|---|
| `prompt.py` | the words of every prompt (standard library only; `tests/test_xiangqi_repro.py` rebuilds every recorded prompt with it) |
| `common.py` | the board rules, the referee engine and the two command-line models |
| `play.py` | plays a game, one move unless told otherwise |
| `pairs.py` | the paired test on twelve positions: asks, then scores |
| `pairs-results.json` | our 144 answers of the paired test, cleaned: the move, whether it was legal, time and tokens; no raw replies |
| `pairs-scores.json` | their scores; `pairs.py score --results pairs-results.json` works them out again |
| `rescore.py` | checks the published records, and works every score out again without any model |
| `rescore.json` | that second scoring of all five games, the one the notes compare games by |

## Needed

- Python 3.9 or later, and `pip install pyffish==0.0.91` (GPL-3).
- [Fairy-Stockfish](https://github.com/fairy-stockfish/Fairy-Stockfish), tag `fairy_sf_14`, commit `f3e6969d11d1bec17eba26e7ae0e629ad4af71dd` (GPL-3).
- Neither is in this repository, which is under the MIT licence; download them from their own projects.
- **Licences.** common.py, play.py, pairs.py and rescore.py import pyffish and run Fairy-Stockfish; both are under the GPL-3. These
  scripts are our own and are offered under this project's MIT licence. If you pass them on together with pyffish or Fairy-Stockfish (in a
  package or an image, say), that whole bundle has to follow the GPL-3. prompt.py uses the standard library only.
- To play: your own `claude` and `codex` command-line tools, signed in. We used Claude Code 2.1.346 and codex-cli 0.172.0.

The engine as we built it (Apple silicon; other processors were not tried):

```sh
git clone --depth 1 --branch fairy_sf_14 https://github.com/fairy-stockfish/Fairy-Stockfish
git -C Fairy-Stockfish rev-parse HEAD   # must print f3e6969d11d1bec17eba26e7ae0e629ad4af71dd, or do not build
sed -i.bak 's/CXXFLAGS += -fexperimental-new-pass-manager/CXXFLAGS +=/' Fairy-Stockfish/src/Makefile   # newer clang refuses this flag
make -C Fairy-Stockfish/src -j8 build ARCH=apple-silicon COMP=clang largeboards=yes nnue=no
```

Variant `xiangqi`, no NNUE, Hash 128. Scores during play: 4 seconds a position. Scoring again: 3,000,000 nodes, a new engine process for
every search. Whether another processor or build gives the same numbers was not checked.

## Safety and cost

Claude runs with its tools off (`--tools ""`), GPT in a read-only sandbox, each in an empty folder. Requests use your own accounts.
`play.py` asks for one move and `pairs.py ask` for one answer unless you say more. A safety stop with no move ends the game, by the rule.
Unreadable answers are counted over the whole game: at the fifth it pauses.

- The raw replies in `raw/` carry paths of your machine and session details: look before you share or commit them.
- GPT's read-only sandbox can still read files on your disk, and `codex` uses your own settings. `tool_calls` in the state shows whether
  a tool was used; in our records it is 0 throughout.
- `safety_stops` comes from the result line of the `claude` command and depends on its version (seen in 2.1.346: the number of stops, 0
  for none). A version that does not give it: it is recorded as unknown (`null`) with a note, never as 0.

## Not the same bytes as what ran

These are tidied copies. Taken out: reading the usage records of the accounts and the stops tied to them, local paths, and the notes of
the command-line tools' retries. Merged: the five copies of the match program (they differed in the sentence added to a prompt) into
`play.py` with `--red`, `--black` and `--first-game`; the test's two programs into `pairs.py`. The prompts are the same byte for byte.

SHA-256 of the files that ran. The first game had no hash written beforehand: its figure is of the file as it stood afterwards.

| Ran | File | sha256 |
|---|---|---|
| first game | match.py | `ddb6b476ed183539b88decfb18906ed46be07b829d7d4d8ce1dcb5922f865c13` |
| second game | match.py | `476808827b6b5a2105570f4538891961916cd4b63367486492ac710b84a7cccb` |
| third game | match.py | `c74a652a7127ad949f6f5f1096bcacac354922d6fcae502d1632b197311fed22` |
| play-on and fourth game | match.py | `1196e53a238b16c82ccbd7417f83b67cc3fe1363939d83f95e02bfcbc48adc6f` |
| fifth game | match.py | `183ec65ea0cadb0f99a9c0460b4193643efefb37281524493e8e4b437960d962` |
| paired test | match.py | `71057220fdfae1cc6c6d8dbe1269c1472d0211d07e9e65a979f9fbd8b7c3cd3b` |
| paired test | ab.py | `cad69ef69c5dd3c929d01a78a64ac93f58a1c7f19b450aa736340826cfd3c9d5` |
| paired test | score.py | `9be12f3a3a984a57149d0a821ae9c8300ec8501dfcf817fa018038f9f0cc3ac1` |
