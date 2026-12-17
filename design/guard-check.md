# 守門與主廚畫面：用實際渲染檢查（卡 guard-board）

這份記錄用 guard-core 實際渲染出來的頁面檢查守門顯示的結果，也說明主廚相關畫面的設計，最後列出要 dev 改的地方。守門各級別的設計本身見 feat/guard-board 的 `design/guard.md`，這裡不重複。

## 1. 怎麼重現

```
python3 design/render_guard.py [輸出目錄]
```

這支腳本用虛構資料（acme-web、orbit-ml、kiwi-docs、lab-notes、pixel-app）呼叫 `board.render_board` 和 `board.render_project`，中英兩語各輸出一份看板、一份守門資料過舊的看板，以及每個專案的專案頁，共 16 個檔。它不讀這台機器上的任何資料。

資料涵蓋所有級別：

- **卡片：**ok、warn、hold、stop、none，以及一張「（agent 自訂）」的卡。
- **專案：**ok、warn、hold、stop、none。
- **過舊：**stale 另外輸出看板和專案頁各一份。

我在 1440px 和 390px（手機直式）兩種寬度截圖檢查過，中英文都看了。

主廚的部分 `board.py` 還沒有輸出，所以腳本裡的 `chef_mock()` 會先把第 3 節的 HTML 貼進實際頁面，方便直接在頁面上檢查。等 dev 照第 4 節做完，就把 `chef_mock()` 刪掉。

## 2. 檢查結果與這次的修正

這次只改 `caimander/board.css`，沒有改 Python。

| 看到的問題 | 修正 |
|---|---|
| 級別符號（● ▲ ‖ ✕ ? –）用固定寬度 1.1em，小字時符號和文字黏在一起 | 改成符號後面留 0.35em 間距（專案欄是 0.4em） |
| 手機上英文的配額數字從中間斷行（`41.6k /` 換行 `40.0k`） | `.gs b` 不換行，數字整組換到下一行 |

在實際頁面上確認沒問題的部分：

- **六個級別：**卡片、專案欄、專案頁、等你確認的橘色卡上都分得出來；擋下的兩級在橘色卡上反白。
- **手機直式：**頁首三個窗口、配額條、卡片的守門行都沒有溢出。
- **英文標籤：**最長的「Far over budget, all work stopped 126%」在 390px 寬的卡片裡放得下。
- **「（agent 自訂）」：**接在配額後面，中英都正常。

## 3. 主廚相關畫面

CSS 已經加進 `caimander/board.css`（`.fc`、`.gd.chef`、`.gx`）。HTML 由 dev 照下面的寫法輸出。

### 3.1 主廚開的卡（`"from": "chef"`）

卡片標題後面加一個小標籤，樣式跟截圖數量的「圖 N」同一類，用青色外框，不用叫號色：

```html
<summary>Login times out on slow networks<span class="fc">主廚開卡</span><small>demo-pm</small>…</summary>
```

- **點開的卡片：**詳細列表在「代號」後面加一列 `<dt>開卡</dt><dd>主廚</dd>`。
- **專案頁：**「全部任務」表格的標題後面，加同一個 `<span class="fc">`。
- **等你確認的橘色卡：**標籤自動反白（白字、淡色框）。
- **其他值：**`from` 不是 `"chef"`，或沒有這個欄位時，什麼都不顯示。這個欄位只供顯示，不影響排序、額度或守門。

### 3.2 主廚本週的額度（專案頁）

放在「本週配額與用量」那一區，專案配額條的下面、「讀取快取另計」的上面。用跟專案同一套級別（`g-ok` 到 `g-stop`、`g-stale`），再加上 `chef`：

```html
<div class="gd chef g-ok">
  <div class="gl"><span class="gk">主廚本週額度・用量正常 13%</span><span class="gv">41.2k / 300.0k</span></div>
  <span class="gt" role="img" aria-label="主廚本週額度已用 13%"><i style="width:11.4%"></i></span>
  <p class="gx">其中用在這個專案 8.4k・主廚開的卡 1 張</p>
</div>
```

- **長條寬度：**跟專案一樣，`min(百分比 / 1.2, 100)%`。
- **何時顯示：**只有 config 裡有 `guard.agent_budgets.chef`，而且主廚本週在這個專案用過 token 或開過卡時才顯示。其他專案的專案頁不放，避免每一頁都多一塊。
- **主廚被擋下時：**到 hold 或 stop 時，整塊跟專案一樣變成叫號色，但不加說明句。主廚只是協助的角色，提高它的額度不急，所以不在專案頁放「怎麼辦」。

### 3.3 文案 key（建議）

| key | zh-Hant | en |
|---|---|---|
| `card.from_chef` | 主廚開卡 | Opened by chef |
| `card.from` | 開卡 | Opened by |
| `card.from.chef` | 主廚 | chef |
| `guard.chef` | 主廚本週額度・{label} | Chef this week · {label} |
| `guard.chef_here` | 其中用在這個專案 {used}・主廚開的卡 {n} 張 | {used} of it on this project · {n} cards opened by the chef |
| `guard.chef_aria` | 主廚本週額度已用 {p}% | {p}% of the chef's weekly allowance used |

`{label}` 沿用 `guard.ok` 到 `guard.stop` 的文字，例如「用量正常 13%」。`guard.chef_here` 的張數要處理單複數（1 card / 2 cards）。

## 4. 要 dev 改的地方

依重要程度排序。

1. **過舊說明句的時間寫錯（中英都錯）。**`guard.help.stale` 裡的 `{age}` 帶進來的是「42 分鐘前」或「42m ago」，所以句子變成「已經 42 分鐘前 沒收到用量」和「for 42m ago」。請改成傳一段時間長度，例如「42 分鐘」或「42 minutes」；或保留 `ago()`，把句子改成：
   - zh：「最後一次收到用量是 {age}，所以這裡的數字可能不是最新的，這段時間也不會自動暫停任何工作。要恢復，請讓 caimander 保持執行。」
   - en：「The last usage came in {age}, so these numbers may be out of date, and nothing is paused automatically meanwhile. To fix it, keep caimander running.」
2. **中文說明句和設定方法之間多一個空白。**`guard_bar()` 用 `" " + t("guard.how")` 串接，中文會變成「…本週配額。 設定方法：…」。中文不要加空白，英文保留。
3. **主廚開卡：**解析 CSF 卡片的 `from` 欄位，照 3.1 輸出 `.fc` 標籤和詳細列；`board --json` 也帶上 `from`。SPEC 第 3 節要加這個欄位（見 feat/chef 的 `skills/chef/IMPL-NOTES.md`）。
4. **主廚本週額度：**`Usage` 要帶 `guard.agent_budgets` 裡每個 agent 的本週用量、額度和每個專案的用量，`render_project` 照 3.2 輸出。
5. **專案頁「等你拍板」的卡片沒有守門行。**看板上的卡片有，專案頁卻沒有；而專案頁正是使用者決定要不要加額度的地方。請在 `ask()` 的卡片也加上 `card_guard()`。
6. **讀取快取是 0 時顯示「0.00M」。**`tokens(0)` 應該顯示「0」。
7. **卡片詳細列的「Token 7 天」和守門行的用量對不起來。**守門行寫「配額 61.0k / 200.0k」，詳細列卻是「—」，因為兩者的資料來源和期間不同。建議詳細列直接改成「本週已用 / 配額」，跟守門行用同一個數字。至少在守門開啟時，不要讓同一張卡出現兩個互相矛盾的數字。

## 5. 文件

README 中英兩版的「用量守門」都改成：先講它做什麼，接著是六個步驟的安裝、被擋下時怎麼辦，最後是排錯表。

- **兩語對齊：**中英兩版段落一一對應，排錯表的列數和順序相同。表裡引用的訊息，照 `caimander/i18n.py` 裡實際的文字寫。
- **不重抄格式：**格式只連到 SPEC（卡片的 `budget` 欄位見 SPEC 第 3 節）。設定鍵只連到「設定」那張表，不重抄。

主廚的 README 草稿放在 feat/chef 的 `skills/chef/README.md`。
