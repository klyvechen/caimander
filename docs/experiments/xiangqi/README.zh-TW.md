# 兩個模型下象棋：程式

[English](README.md)。這是兩篇象棋研究筆記（`articles/xiangqi/`、`articles/xiangqi-look-ahead/`）背後的程式。可以照著重做；模型回答的內容會不同。

| 檔案 | 做什麼 |
|---|---|
| `prompt.py` | 每一則提示詞的文字（只用標準函式庫；`tests/test_xiangqi_repro.py` 用它重建所有紀錄裡的提示詞） |
| `common.py` | 棋規、當裁判的引擎、兩個命令列模型 |
| `play.py` | 下棋，沒指定就只下一步 |
| `pairs.py` | 12 個局面的配對測試：提問、評分 |
| `pairs-results.json` | 配對測試我們的 144 個答案（整理過：走法、是否合法、時間與 token；沒有原始回覆） |
| `pairs-scores.json` | 它們的分數；`pairs.py score --results pairs-results.json` 可重算 |
| `rescore.py` | 核對公開的棋譜，不用任何模型把分數重算一次 |
| `rescore.json` | 五局的重算結果，兩篇筆記跨局比較以它為準 |

## 需要什麼

- Python 3.9 以上，`pip install pyffish==0.0.91`（GPL-3）。
- [Fairy-Stockfish](https://github.com/fairy-stockfish/Fairy-Stockfish)，tag `fairy_sf_14`，commit `f3e6969d11d1bec17eba26e7ae0e629ad4af71dd`（GPL-3）。
- 兩者都不在本專案裡（本專案是 MIT 授權），請從它們自己的網址下載。
- **授權。** common.py、play.py、pairs.py、rescore.py 會 import pyffish，並執行 Fairy-Stockfish；兩者都是 GPL-3。這幾支腳本本身是我們寫的，以本專案的 MIT 授權提供。如果你把它們和 pyffish 或 Fairy-Stockfish 一起散佈（例如打包、做成映像檔），那一整包要照 GPL-3。prompt.py 只用標準函式庫。
- 要下棋：自己登入好的 `claude` 和 `codex` 命令列工具。我們用的是 Claude Code 2.1.346、codex-cli 0.172.0。

我們的編譯方式（Apple 晶片；其他處理器沒試過）：

```sh
git clone --depth 1 --branch fairy_sf_14 https://github.com/fairy-stockfish/Fairy-Stockfish
git -C Fairy-Stockfish rev-parse HEAD   # 要印出 f3e6969d11d1bec17eba26e7ae0e629ad4af71dd，否則不要編譯
sed -i.bak 's/CXXFLAGS += -fexperimental-new-pass-manager/CXXFLAGS +=/' Fairy-Stockfish/src/Makefile   # 新版 clang 不認得這個參數
make -C Fairy-Stockfish/src -j8 build ARCH=apple-silicon COMP=clang largeboards=yes nnue=no
```

variant `xiangqi`、不用 NNUE、Hash 128。下棋當時每個局面算 4 秒；重算用固定 3,000,000 節點、每次搜尋開新的引擎程序。
換處理器或編譯方式結果是否相同，沒有驗過。

## 安全與用量

Claude 的工具關掉（`--tools ""`），GPT 在唯讀沙盒，兩邊都在空資料夾執行。提問用你自己的帳號。
`play.py` 預設只問一步、`pairs.py ask` 預設只問一題，要多問得明講。安全機制中止且沒有走法時，照規則結束該局。
讀不懂的回答整局累計，滿 5 次暫停。

- `raw/` 裡的原始回覆帶有你本機的路徑和 session 資訊：分享或提交前先自己看過。
- GPT 的唯讀沙盒仍讀得到你磁碟上的檔案，`codex` 也會用你自己的設定。狀態檔裡的 `tool_calls` 會顯示有沒有用到工具；我們的紀錄都是 0。
- `safety_stops` 來自 `claude` 命令列的結果行，依版本而定（2.1.346 看得到：有中止是次數，沒有是 0）。讀不到時記成「不知道」（`null`）並提示，不當 0。

## 和當時跑的不是同一份位元組

這裡是整理過的版本。拿掉了：讀帳號用量紀錄和依它停下的部分、本機路徑、命令列工具重試次數的紀錄。合併了：五份下棋程式（只差加在提示裡的那一句）
併成 `play.py` 的 `--red`、`--black`、`--first-game`；測試的兩支併成 `pairs.py`。提示詞逐字相同。

實際執行檔案的 SHA-256。第一局沒有事先寫雜湊：它的值是事後的檔案。

| 哪一次 | 檔案 | sha256 |
|---|---|---|
| 第一局 | match.py | `ddb6b476ed183539b88decfb18906ed46be07b829d7d4d8ce1dcb5922f865c13` |
| 第二局 | match.py | `476808827b6b5a2105570f4538891961916cd4b63367486492ac710b84a7cccb` |
| 第三局 | match.py | `c74a652a7127ad949f6f5f1096bcacac354922d6fcae502d1632b197311fed22` |
| 延長賽與第四局 | match.py | `1196e53a238b16c82ccbd7417f83b67cc3fe1363939d83f95e02bfcbc48adc6f` |
| 第五局 | match.py | `183ec65ea0cadb0f99a9c0460b4193643efefb37281524493e8e4b437960d962` |
| 配對測試 | match.py | `71057220fdfae1cc6c6d8dbe1269c1472d0211d07e9e65a979f9fbd8b7c3cd3b` |
| 配對測試 | ab.py | `cad69ef69c5dd3c929d01a78a64ac93f58a1c7f19b450aa736340826cfd3c9d5` |
| 配對測試 | score.py | `9be12f3a3a984a57149d0a821ae9c8300ec8501dfcf817fa018038f9f0cc3ac1` |
