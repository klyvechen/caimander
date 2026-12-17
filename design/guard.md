# 用量守門的看板顯示（卡 guard-board）

這份是看板上「用量守門」的設計，對應 dev 的 guard-core。dev 只要照這份的 class 名稱和文案 key 輸出 HTML 就好，Python 由 dev 負責改。

- `design/guard.css`：直接貼到 `caimander/board.css` 的配額規則後面。只用 board.css 已有的變數，沒有新增顏色。
- `design/guard.html`：靜態示範頁，中英兩語、每一級的卡片、專案欄、專案頁都有。由 board.css 加 guard.css 產生，資料都是虛構的。

## 1. 六種狀態

用量是「本週已用 / 配額」。卡片和專案頁用同一套分級。

| class | 條件 | 中文 | English | 符號 | 外框 | 長條 |
|---|---|---|---|---|---|---|
| `g-ok` | 低於 80% | 配額內 N% | Within budget N% | ● 青色 | 無 | 實心青色 |
| `g-warn` | 80% 以上，未滿 100% | 接近配額 N% | Near budget N% | ▲ | 無，文字和長條改琥珀色 | 實心琥珀色 |
| `g-hold` | 100% 以上，未滿 120% | 已擋新指令 N% | New prompts blocked N% | ‖（暫停） | 叫號色色塊 | 實心深色 |
| `g-stop` | 120% 以上 | 已擋工具呼叫 N% | Tool calls blocked N% | ✕ | 叫號色色塊，底部加 4px 深色粗線 | 深色和亮橘的斜紋 |
| `g-stale` | 守門資料過舊 | 守門資料過舊・42 分鐘前 | Guard data stale · 42m ago | ? | 虛線框 | 灰色斜紋，顯示最後一次的數字 |
| `g-none` | 沒有配額 | 沒有配額 | No budget | – | 無，灰字 | 不畫長條，只顯示用量 |

級別的界線：80%、100%、120% 都算進比較高的那一級，例如剛好 100% 就是 `g-hold`。這要跟 guard-core 擋下的時間點一致，請 dev 確認。

**過舊和沒有配額優先。** 守門資料過舊時一律顯示 `g-stale`，不管最後一次的數字是多少，因為那個數字已經不能代表現在擋不擋。沒有配額時顯示 `g-none`。

## 2. 不只靠顏色（色盲也分得出來）

每一級同時用五種方式區分，拿掉顏色也看得出是哪一級：

1. **文字：**每一級的字都不同，而且直接寫出後果（已擋新指令、已擋工具呼叫），不只寫百分比。
2. **符號：**● ▲ ‖ ✕ ? –，形狀都不同。符號用 CSS `::before` 加上，並設成 `content:"▲"/""`，讓螢幕閱讀器不唸符號，只唸文字。
3. **長條的填法：**實心、深色實心、斜紋、灰色斜紋，四種都不同。
4. **刻度：**長條的範圍是 0 到 120%，在 80% 和 100% 畫刻度線。看長條超過哪條刻度，就知道是哪一級，不用分辨顏色。
5. **外框：**無框、色塊、色塊加粗底線、虛線框。

擋下的兩級（hold 和 stop）都用叫號色，因為兩者都要你決定（提高配額或換工具）。這延續 DESIGN.md 的 One Caller 規則：只有需要你決定的事才用叫號色，警告只用琥珀色，避免警報疲勞。兩者的差別靠文字、符號、斜紋和粗底線來分。

斜紋會被 impeccable 判成「裝飾性斜紋」。這裡的斜紋是狀態標記，不是裝飾，所以已在 `.impeccable/config.json` 對 `design/guard.html` 和 `caimander/board.css` 忽略這條規則，並寫明原因。

## 3. 卡片：建議的 ai 和配額

收合的卡片在 `<small>` 下面加一行 `.gc`，同一行放守門級別、建議的工具和模型、這張卡的配額：

```html
<li class="c d"><details class="cd"><summary>OAuth callback 錯誤處理與重試機制…<small>demo-dev</small>
  <span class="gc g-warn">
    <span class="gk">接近配額 86%</span>
    <span class="gs">建議 <b>claude-code · sonnet-5-5</b>　配額 <b>34.4k / 40k</b></span>
  </span>
</summary>…</details></li>
```

- **`.gk`：**級別的文字，含百分比。`g-none` 時寫「沒有配額」，不寫百分比。
- **`.gs`：**建議（`建議 {ai}`）加配額（`配額 {used} / {limit}`）。ai 寫成「工具 · 模型」，例如 `claude-code · sonnet-5-5`。中間的點用半形 ` · `。沒有配額時寫「沒設配額」。沒有建議的 ai 時，省略「建議 …」那段，不留空位。
- **等你確認的卡片：**卡片本身已經是叫號色，所以這一行改成反白：擋下的兩級變成白底、叫號色字，其他級別用白字。不在橘色卡片上再疊一塊橘色。
- 卡片點開後的詳細內容不變。如果 dev 想在詳細列表加「建議」和「配額」兩列，沿用 `<dt>`/`<dd>` 就可以，不用新增 class。

## 4. 專案欄頂端和專案頁

專案欄頂端用 `.gd`，位置在原本的配額條 `.bud`。有守門資料時，用 `.gd` 取代 `.bud`，兩者不要同時出現。

```html
<div class="gd g-hold">
  <div class="gl"><span class="gk">已擋新指令 104%</span><span class="gv">本週 41.6k / 40k</span></div>
  <span class="gt" role="img" aria-label="已用配額 104%，80% 警告，100% 擋新指令，120% 擋工具呼叫"><i style="width:86.7%"></i></span>
</div>
```

- **長條寬度：**`width = min(百分比 / 1.2, 100)%`，因為長條的右端代表 120%。
- **`g-none`：**不輸出 `.gt`，`.gv` 只放用量。
- **專案頁：**加上 `big` 這個 class（`<div class="gd g-stop big">`），並在長條下面加一句 `<p class="gh">` 說明。專案欄頂端不放這句，避免三欄的標題區被撐高。

專案頁的說明文字：

| 級別 | 中文 | English |
|---|---|---|
| hold | 這個專案的新指令會被擋下。要繼續，請在 config.json 提高配額。 | New prompts to this project are blocked. To go on, raise the budget in config.json. |
| stop | 連工具呼叫也會被擋下，agent 會停在原地。要繼續，請在 config.json 提高配額。 | Tool calls are blocked too, so agents stop where they are. To go on, raise the budget in config.json. |
| stale | 守門資料 {age} 沒更新，上面的數字可能不是現況；實際擋不擋，以守門程式為準。 | Guard data hasn't updated for {age}, so these numbers may be out of date. The guard itself decides what is blocked. |
| none | 沒設配額，所以不會擋。要設，請在 config.json 的 budgets 加上這個專案。 | No budget, so nothing is blocked. To set one, add this project to budgets in config.json. |

ok 和 warn 不加說明。

## 5. 文案 key（中英兩語）

建議 key 名稱如下，跟 `caimander/i18n.py` 現有的 `budget.*` 放在一起。`{p}` 是整數百分比，`{age}` 用 i18n 現有的相對時間格式。

| key | zh-Hant | en |
|---|---|---|
| `guard.ok` | 配額內 {p}% | Within budget {p}% |
| `guard.warn` | 接近配額 {p}% | Near budget {p}% |
| `guard.hold` | 已擋新指令 {p}% | New prompts blocked {p}% |
| `guard.stop` | 已擋工具呼叫 {p}% | Tool calls blocked {p}% |
| `guard.stale` | 守門資料過舊・{age} | Guard data stale · {age} |
| `guard.none` | 沒有配額 | No budget |
| `guard.suggest` | 建議 <b>{ai}</b> | Suggested <b>{ai}</b> |
| `guard.budget` | 配額 <b>{used} / {limit}</b> | budget <b>{used} / {limit}</b> |
| `guard.no_budget` | 沒設配額 | no budget set |
| `guard.sep` | （全形空白） | ` · ` |
| `guard.used` | 本週 {used} / {limit} | {used} / {limit} this week |
| `guard.aria` | 已用配額 {p}%，80% 警告，100% 擋新指令，120% 擋工具呼叫 | {p}% of budget used; warning at 80%, new prompts blocked at 100%, tool calls blocked at 120% |
| `guard.help.hold` / `.stop` / `.stale` / `.none` | 見第 4 節 | 見第 4 節 |

- **用詞：**用「配額」不用「預算」，跟看板現有的 `budget.*` 文案一致。
- **整句：**每一句都是完整的訊息加參數，不拼接片段（design/i18n.md 第 0 節）。
- **寬度：**英文標籤比中文長。`.gk` 設成不換行；卡片上 `.gc` 允許換行，所以窄卡片上建議和配額會掉到第二行，級別文字不會被拆開。兩種語言我都在 1440px 和 390px 截圖看過。

## 6. 檢查結果

- **impeccable detect：**`design/guard.html` 沒有問題（斜紋那條已依第 2 節忽略）。
- **對比：**
  - 琥珀色字 #9a6200 在白卡上是 5.1:1。在灰底 #eef1f0 上只有 4.48:1，所以警告字只能放在白色的卡片和欄位上。現有看板都符合，`.c.d` 本身沒有底色，靠欄位的白底。
  - 叫號色底配白字是 5.85:1。
- **示範資料：**都是虛構的（acme-web、demo-dev、demo-pm、mac-mini），沒有真實的專案名、主機名或路徑。

## 待決定

1. **界線算哪一級：**剛好 100% 和 120% 是不是已經擋下，請 dev 依 guard-core 的實際行為確認。看板必須跟守門程式一致。
2. **「過舊」的門檻：**守門資料多久沒更新算過舊，由 dev 定。看板只負責顯示 `{age}`。
3. **頁首要不要計數：**頁首要不要加一格「被擋 N」，計算被擋的專案數。目前沒做：頁首已經有「超出配額 N」，再加一格容易變成警報疲勞。如果要做，建議把超出配額那格改成「被擋 N」，而不是新增一格。
