# 用量守門的看板顯示（卡 guard-board）

這份是看板上「用量守門」的設計，對應 dev 的 guard-core。dev 只要照這份的 class 名稱和文案 key 輸出 HTML 就好，Python 由 dev 負責改。

- `design/guard.css`：直接貼到 `caimander/board.css` 的配額規則後面。只用 board.css 已有的變數，沒有新增顏色。
- `design/guard.html`：靜態示範頁，中英兩語、每一級的卡片、專案欄、專案頁都有。由 board.css 加 guard.css 產生，資料都是虛構的。

## 1. 六種狀態

用量是「本週已用 / 配額」。卡片和專案頁用同一套分級。

| class | 條件 | 中文 | English | 符號 | 外框 | 長條 |
|---|---|---|---|---|---|---|
| `g-ok` | 低於 80% | 用量正常 N% | On track N% | ● 青色 | 無 | 實心青色 |
| `g-warn` | 80% 以上，未滿 100% | 配額快用完 N% | Running low N% | ▲ | 無，文字和長條改琥珀色 | 實心琥珀色 |
| `g-hold` | 100% 以上，未滿 110% | 配額用完，已暫停新工作 N% | Budget used up, new work paused N% | ‖（暫停） | 叫號色色塊 | 實心深色 |
| `g-stop` | 110% 以上 | 超出太多，已全部停下 N% | Far over budget, all work stopped N% | ✕ | 叫號色色塊，底部加 4px 深色粗線 | 深色和亮橘的斜紋 |
| `g-stale` | 守門資料過舊 | 用量暫時不明・42 分鐘前 | Usage unknown for now · 42m ago | ? | 虛線框 | 灰色斜紋，顯示最後一次的數字 |
| `g-none` | 沒有配額 | 沒設上限 | No limit set | – | 無，灰字 | 不畫長條，只顯示用量 |

級別的界線：80%、100%、110% 都算進比較高的那一級，例如剛好 100% 就是 `g-hold`。百分比用整數比較，看板和 hook 呼叫同一支函式，所以看板顯示的級別一定和實際擋不擋一致（dev 已確認）。

**過舊和沒有配額優先。** 守門資料過舊時一律顯示 `g-stale`，不管最後一次的數字是多少。資料過舊時守門程式一律放行，什麼都不擋，所以這時候顯示任何擋下的級別都是錯的。過舊的門檻預設是超過 10 分鐘，可以在 config 改（dev 已確認）。沒有配額時顯示 `g-none`。

## 2. 不只靠顏色（色盲也分得出來）

每一級同時用五種方式區分，拿掉顏色也看得出是哪一級：

1. **文字：**每一級的字都不同，而且直接寫出後果（已暫停新工作、已全部停下），不只寫百分比。
2. **符號：**● ▲ ‖ ✕ ? –，形狀都不同。符號用 CSS `::before` 加上，並設成 `content:"▲"/""`，讓螢幕閱讀器不唸符號，只唸文字。
3. **長條的填法：**實心、深色實心、斜紋、灰色斜紋，四種都不同。
4. **刻度：**長條的範圍是 0 到 110%，在 80% 和 100% 畫刻度線。看長條超過哪條刻度，就知道是哪一級，不用分辨顏色。
5. **外框：**無框、色塊、色塊加粗底線、虛線框。

擋下的兩級（hold 和 stop）都用叫號色，因為兩者都要你決定（提高配額或換工具）。這延續 DESIGN.md 的 One Caller 規則：只有需要你決定的事才用叫號色，警告只用琥珀色，避免警報疲勞。兩者的差別靠文字、符號、斜紋和粗底線來分。

斜紋會被 impeccable 判成「裝飾性斜紋」。這裡的斜紋是狀態標記，不是裝飾，所以已在 `.impeccable/config.json` 對 `design/guard.html` 和 `caimander/board.css` 忽略這條規則，並寫明原因。

## 3. 白話文案（給非工程師也看得懂）

之後會有給非工程師用的 Mac 選單列 App（這次不做），所以擋下和警告的文案從現在起就用白話寫，看板和 App 共用同一組 i18n key。寫法規則：

1. **講結果，不講機制。**不寫「指令」「工具呼叫」「守門資料」「prompt」「tool call」，改寫成使用者看得到的結果：AI 還做不做事、手上的工作會不會停。
2. **先講發生什麼事，再講怎麼辦。**標籤只講發生什麼事；說明句最後一句一定是「要繼續，請…」。
3. **不嚇人。**不用「錯誤」「失敗」「危險」「警告」「Error」「Warning」，也不用驚嘆號。被擋下是預期中的保護，不是故障。
4. **「怎麼辦」不寫檔名。**說明句只寫「提高這個專案的本週配額」，不寫 config.json。設定方法交給另一個 key `guard.how`，只有看板顯示，App 可以換成自己的設定畫面。
5. **數字照常顯示**（86%、41.6k / 40k），白話不代表拿掉數字。

| 級別 | 標籤 | 說明句 |
|---|---|---|
| ok | 用量正常 / On track | （不加） |
| warn | 配額快用完 / Running low | （不加；如果 App 要通知，用：本週配額已用 86%，用完後 AI 會暫停接新工作。/ 86% of this week's budget is used. When it runs out, the AI will pause new work.） |
| hold | 配額用完，已暫停新工作 / Budget used up, new work paused | 本週的配額用完了，AI 不再接新的指令，並被要求收尾：存檔、commit、更新進度。要繼續，請提高這個專案的本週配額。/ This week's budget is used up. The AI takes no new prompts and is told to wrap up: save, commit and update its progress. To go on, raise this project's weekly budget. |
| stop | 超出太多，已全部停下 / Far over budget, all work stopped | 用量超過配額一成，AI 已經全部停下，連手上的工作也暫停了。要繼續，請提高這個專案的本週配額。/ Usage is more than 10% over budget, so the AI has stopped, including the work it was on. To go on, raise this project's weekly budget. |
| stale | 用量暫時不明 / Usage unknown for now | 最後一次收到用量是 {age}，所以這裡的數字可能不是最新的，這段時間也不會自動暫停任何工作。要恢復，請讓 caimander 保持執行。/ The last usage came in {age}, so these numbers may be out of date, and nothing is paused automatically meanwhile. To fix it, keep caimander running. |
| none | 沒設上限 / No limit set | 這個專案沒設每週上限，所以不會暫停。想控制用量，可以替它設一個本週配額。/ This project has no weekly limit, so it never pauses. To keep usage in check, set a weekly budget for it. |

hold 的行為（guard-core 4074959）：100% 到 110% 之間，守門擋新的指令，並請 AI 收尾：存檔、commit、更新進度；到 110% 連工具呼叫也擋。stale 時守門程式一律放行。上表 hold、stop、stale 的說明句和 `caimander/i18n.py` 的 `guard.help.*` 一字不差。

## 4. 卡片：建議的 ai 和配額

收合的卡片在 `<small>` 下面加一行 `.gc`，同一行放守門級別、建議的工具和模型、這張卡的配額：

```html
<li class="c d"><details class="cd"><summary>OAuth callback 錯誤處理與重試機制…<small>demo-dev</small>
  <span class="gc g-warn">
    <span class="gk">配額快用完 86%</span>
    <span class="gs">建議 <b>claude-code · sonnet-5-5</b>　配額 <b>34.4k / 40k</b></span>
  </span>
</summary>…</details></li>
```

- **`.gk`：**級別的文字，含百分比。`g-none` 時寫「沒設上限」，不寫百分比。
- **`.gs`：**建議（`建議 {ai}`）加配額（`配額 {used} / {limit}`）。ai 寫成「工具 · 模型」，例如 `claude-code · sonnet-5-5`。中間的點用半形 ` · `。沒有配額時改寫「已用 {used}」，不重複「沒設上限」。沒有建議的 ai 時，省略「建議 …」那段，不留空位。
- **等你確認的卡片：**卡片本身已經是叫號色，所以這一行改成反白：擋下的兩級變成白底、叫號色字，其他級別用白字。不在橘色卡片上再疊一塊橘色。
- 卡片點開後的詳細內容不變。如果 dev 想在詳細列表加「建議」和「配額」兩列，沿用 `<dt>`/`<dd>` 就可以，不用新增 class。

## 5. 專案欄頂端和專案頁

專案欄頂端用 `.gd`，位置在原本的配額條 `.bud`。有守門資料時，用 `.gd` 取代 `.bud`，兩者不要同時出現。

```html
<div class="gd g-hold">
  <div class="gl"><span class="gk">配額用完，已暫停新工作 104%</span><span class="gv">本週 41.6k / 40k</span></div>
  <span class="gt" role="img" aria-label="本週配額已用 104%；用到 80% 提醒，100% 暫停新工作，110% 全部停下"><i style="width:94.5%"></i></span>
</div>
```

- **長條寬度：**`width = min(百分比 / 1.1, 100)%`，因為長條的右端代表 110%。
- **`g-none`：**不輸出 `.gt`，`.gv` 只放用量。
- **專案頁：**加上 `big` 這個 class（`<div class="gd g-stop big">`），並在長條下面加一句 `<p class="gh">` 說明，內容是第 3 節的說明句。看板上，`guard.how` 接在說明句後面，寫成另一句。專案欄頂端不放說明句，避免三欄的標題區被撐高。

`guard.how`（只在看板顯示）：「設定方法：在 config.json 的 budgets 改這個專案的 weekly_tokens。」/ "To change it, edit weekly_tokens for this project under budgets in config.json."

## 5.1 頁首：守門資料停了（`guard.stalled`）

守門資料超過 `max_age` 沒更新時，守門一律放行，等於整個關掉了。這要使用者去處理（讓 caimander 保持執行），所以不放在灰色的「需要留意」列裡，而是獨立成一條橫帶，放在頁首正下方、「需要留意」上面。

```html
<div class="stall" role="status"><div class="wrap">守門資料停了：最後一次更新是 42 分鐘前，目前不會擋任何工作。請讓 caimander 保持執行。</div></div>
<div class="probs">…</div>
```

- **顏色：**用叫號色，因為這是要你處理的事；和「等你確認」同一個顏色，不新增警示色。底部 3px 深色粗線，跟 g-stop 同一種「停了」的記號。
- **不只靠顏色：**前面有一個虛線框的「?」，跟 g-stale 的記號相同，色盲也看得出這是「資料不明」。
- **手機：**文字會換行，「?」框固定在第一行左邊，不會被擠掉。
- **只出現一次：**這條只放在看板；卡片和專案欄上仍是 g-stale 的虛線樣式，不重複用叫號色，避免整頁都變橘。
- **`role="status"`：**不用 `alert`，因為頁面是重新整理才會更新，不會中途跳出來。

## 6. 文案 key（中英兩語）

建議 key 名稱如下，跟 `caimander/i18n.py` 現有的 `budget.*` 放在一起。`{p}` 是整數百分比，`{age}` 用 i18n 現有的相對時間格式。

| key | zh-Hant | en |
|---|---|---|
| `guard.ok` | 用量正常 {p}% | On track {p}% |
| `guard.warn` | 配額快用完 {p}% | Running low {p}% |
| `guard.hold` | 配額用完，已暫停新工作 {p}% | Budget used up, new work paused {p}% |
| `guard.stop` | 超出太多，已全部停下 {p}% | Far over budget, all work stopped {p}% |
| `guard.stale` | 用量暫時不明・{age} | Usage unknown for now · {age} |
| `guard.none` | 沒設上限 | No limit set |
| `guard.suggest` | 建議 <b>{ai}</b> | Suggested <b>{ai}</b> |
| `guard.budget` | 配額 <b>{used} / {limit}</b> | budget <b>{used} / {limit}</b> |
| `guard.no_budget` | 已用 <b>{used}</b> | used <b>{used}</b> |
| `guard.sep` | （全形空白） | ` · ` |
| `guard.used` | 本週 {used} / {limit} | {used} / {limit} this week |
| `guard.stalled` | 守門資料停了：最後一次更新是 {age}，目前不會擋任何工作。請讓 caimander 保持執行。 | Guard stopped: its data was last made {age}, so nothing is being limited. Keep caimander running. |
| `guard.aria` | 本週配額已用 {p}%；用到 80% 提醒，100% 暫停新工作，110% 全部停下 | {p}% of this week's budget used; reminder at 80%, new work paused at 100%, everything stops at 110% |
| `guard.help.hold` / `.stop` / `.stale` / `.none` | 見第 3 節 | 見第 3 節 |
| `guard.notify.warn` | 見第 3 節（給 App 通知用，看板不顯示） | 見第 3 節 |
| `guard.how` | 見第 5 節（只在看板顯示） | 見第 5 節 |

- **用詞：**用「配額」不用「預算」，跟看板現有的 `budget.*` 文案一致。
- **整句：**每一句都是完整的訊息加參數，不拼接片段（design/i18n.md 第 0 節）。
- **寬度：**英文標籤比中文長。`.gk` 設成不換行；卡片上 `.gc` 允許換行，所以窄卡片上建議和配額會掉到第二行，級別文字不會被拆開。兩種語言我都在 1440px 和 390px 截圖看過。

## 7. 檢查結果

- **impeccable detect：**`design/guard.html` 沒有問題（斜紋那條已依第 2 節忽略）。
- **對比：**
  - 琥珀色字 #9a6200 在白卡上是 5.1:1。在灰底 #eef1f0 上只有 4.48:1，所以警告字只能放在白色的卡片和欄位上。現有看板都符合，`.c.d` 本身沒有底色，靠欄位的白底。
  - 叫號色底配白字是 5.85:1。
- **示範資料：**都是虛構的（acme-web、demo-dev、demo-pm、mac-mini），沒有真實的專案名、主機名或路徑。

## 已決定

1. **白話文案和實際行為：**dev 已確認並改好 stale 的說明句，見第 3 節。
2. **界線：**剛好 80%、100%、110% 都算進較高一級，用整數比較，看板和 hook 用同一支函式。
3. **過舊的門檻：**預設超過 10 分鐘，可以在 config 改。看板只負責顯示 `{age}`。
4. **頁首：**不新增「被擋 N」，沿用「超出配額 N」那一格（PM 決定）。
