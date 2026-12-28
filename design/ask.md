# Answering a waiting card on the board (board-ask)

The design for card board-ask: the user answers a `waiting` card on the board itself. The format and the server rules are the PM's draft (SPEC section 3 once dev writes it). This file is the board side: markup, class names, words and states.

- `design/ask.css`: the CSS. Append it to `caimander/board.css`.
- `design/render_ask.py`: renders the real overview and project pages with made-up data and puts the answer area into each waiting card. Its `ask_area()` and `text_form()` are the reference markup, and its `COPY` table holds the words in both languages, ready for `i18n.py`. Run `python3 design/render_ask.py [outdir]` and open the pages at 1440 and 390 px wide.

## 1. Where it goes

- **Project page, "Your call N":** every waiting card with a valid `ask` gets the answer area at the end of its `<li class="c w dw">`. The area is at most 46rem wide, so on a wide screen the buttons and the box stay a reading width.
- **Overview, each column:** the same area goes inside the card's `<details class="cd">`, after the facts list `<dl class="cm">`. The card stays closed by default; its small line says "· Answer here" (`ask.open`), so the user knows they can open it and answer.
- **The small line of a card that has an `ask`:** no "Reply to …" any more, since the answer is right there. Use `ask.small_linked` on the project page ("demo-pm @ mac-mini · ID pricing-annual"), and the agent plus `ask.open` on the overview.
- **A waiting card without `ask`, or with a malformed one:** unchanged from today.

## 2. States

| State | When | What the card shows |
|---|---|---|
| Choose | `ask.options` and no answer file | "Choose an answer", one button per option, then "Other (type it)" |
| Other, open | the user opened "Other" | a box (up to 500), "Send answer" |
| Type | `ask.text` and no answer file | "Your answer", the hint, a box (up to `max`), "Send answer" |
| Second yes | `ask.kind` is one of the six | a framed sentence before the controls (3.) |
| Answered | an answer file, card still `waiting` | the card leaves the calling fill (4.) |
| Saved, not delivered | answered, but herdr did not take the message | answered, plus an amber box with the line to paste |
| Field refused | a POST that failed a field rule | the page again, that card's field open, the text kept, the error above the box |
| Refused page | 403, 409, 410, 500 | a page of its own (6.) |

## 3. The six kinds (`ask.kind`)

Before the controls, one sentence in a frame, with a small white tag "Second yes / 要再確認":

> This is about {kind}: after you send it, {who} asks you once more by PIN, voice or chat, and waits for your yes.

`{kind}` comes from `kind.spend`, `kind.deploy`, `kind.publish`, `kind.delete`, `kind.settings` or `kind.keys`. The buttons stay the same. No new colour, no icon: the frame and the word carry it, so it reads the same to a colour-blind user and in forced colours. If the user later decides the board answer is enough for these six, drop the sentence; nothing else changes.

When such a card is answered, the answer line gets a second line, `ask.done_twice`: "{who} will still ask you once more before acting."

## 4. Answered, waiting for the agent

The user's part is done, so the card stops calling (The One Caller Rule): `class="c dw ak-d"` on the project page, `class="c ak-d"` on the overview. White panel, hairline border, the title, a teal small line "Answered; demo-pm is on it" (`ask.done`), then what was answered:

- an option: "You chose **Teal** · 10:32" (`ask.chose`; the label is the option's label from the card, escaped);
- typed: "You wrote **Offer a full refund…** · 09:58" (`ask.wrote`; the text masked, escaped and cut at 60 characters).

**Dev: count only unanswered cards.** "Your call N", the column's "Needs you N", the page bar and the header display count waiting cards that have no answer yet. The answered ones come after the unanswered ones in the same list. A project whose waiting cards are all answered shows "Needs you 0" unlit. The render script does not do this counting, so its pages still show 8.

**Saved, not delivered.** When herdr did not take the message, the answered card adds an amber box (`.ak-x`):

> **Saved, not delivered**
> Your answer is saved, but it did not reach demo-pm. Paste this line in its window:
> `[caimander board: user answer] card=deploy-friday`

The line is `<code>` and can be selected with one click (`user-select:all`). It carries the card id only, never a path or the typed text. The agent reads the answer file itself. The box stays until the card is `done`. A retry button is out of scope.

## 5. The markup

The project page, a card with options; `ACTION` and the token come from dev:

```html
<div class="ak">
  <p class="ak-2"><b>Second yes</b>This is about spending money: after you send it, …</p>   <!-- only for the six kinds -->
  <form method="post" action="ACTION">
    <input type="hidden" name="t" value="ONE-TIME-TOKEN"><input type="hidden" name="card" value="ci-runner">
    <fieldset><legend>Choose an answer</legend>
      <div class="ak-o">
        <button type="submit" name="option" value="upgrade">Upgrade, about USD 40 a month</button>
        <button type="submit" name="option" value="keep">Keep the current plan</button>
      </div>
    </fieldset>
  </form>
  <details class="ak-y"><summary>Other (type it)</summary>
    <form method="post" action="ACTION">
      <input type="hidden" name="t" …><input type="hidden" name="card" …><input type="hidden" name="option" value="other">
      <label for="ak-ci-runner-o">Your answer</label>
      <textarea id="ak-ci-runner-o" name="text" maxlength="500" rows="3" aria-describedby="ak-ci-runner-o-n"></textarea>
      <div class="ak-f"><span class="ak-n" id="ak-ci-runner-o-n">Up to 500 characters</span><button type="submit">Send answer</button></div>
    </form>
  </details>
  <p class="ak-h">Your answer goes straight to demo-pm. Only the first one counts.</p>
</div>
```

- **One click answers.** Each option is its own submit button, so there is no "select, then send" step. "Other" is a second form inside `<details>`, so typed text never rides along with a button click.
- **Typed card (`ask.text`):** the same `form` without the hidden `option`. Put the hint (agent text) in `<p class="ak-h" id="…-h">` above the box. List it in `aria-describedby` together with the limit.
- **Ids:** `ak-<card id>`, plus `-o` for the box under "Other". A card id is unique within a project, but the overview shows every project on one page. On the overview, prefix the project name, for example `ak-acme-web-ci-runner`, so two projects with the same card id do not clash.
- **A refused field:** add `<p class="ak-e" id="…-e">` above the box, `aria-invalid="true"` on the box, and `…-e` to its `aria-describedby`. Keep the text the user typed. If the refused field is "Other", render its `<details>` with `open`.
- **No JavaScript.** `maxlength` stops typing at the limit. The server still checks the length after it removes control characters. There is no live counter.
- **Every label, hint, option label and typed text is untrusted:** mask it, remove control characters and HTML-escape it, like a title. An option id goes into a `value` attribute, escaped. Its format rule (`[a-z0-9_-]{1,32}`, not `other`) keeps it plain.

## 6. After the POST

- **Success:** `303 See Other` to the page the form was on, with `#ak-<card id>` (the overview adds the project prefix). The overview also carries `?open=<project>`. The anchor leads to the oldest question left, or a receipt when none remain. The submitted card reads "Answered". No separate "thank you" page, no flash message: the card's state says it.
- **A field rule failed** (empty text, too long, an option that is no longer on the card): status `400`. Render the page the form was on, with that card in the "Field refused" state. Words:
  - `ask.err_empty`: "Write an answer first."
  - `ask.err_long`: "That is {n} characters; the limit is {max}. Shorten it."
  - `ask.err_option`: "That option is gone. Reload the board and choose again."
- **Refused for other reasons:** a page of its own. It uses the board's shell, one white panel (`.akp`, `role="alert"`), a heading, one sentence and a link back ("Back to acme-web", a relative link built by the program):

| Status | Heading (`ask.NNN_h`) | Sentence (`ask.NNN`) |
|---|---|---|
| 403 (Host, Origin, token or Content-Type wrong) | This page has expired; nothing was sent | The board restarted, or this page was open too long. Reload the board and answer again. |
| 409 (already answered) | This card is already answered | The board keeps only the first answer: at {time} you chose "{label}". To change it, tell {who} directly. |
| 410 (card no longer waiting, gone, or its ask changed) | This card no longer needs you | {who} has changed this card, so nothing was sent. Go back to see where it stands. |
| 500 (writing the answer failed) | Your answer was not saved | Writing the answer file failed, so nothing was sent. Try again; if it keeps failing, check the terminal running caimander. |

- **The 403 page shows one sentence for every cause.** The page does not say which check failed: telling a forged request which rule it broke helps no one. For a typed answer in 409, use "you wrote" with the first 60 characters.
- **Dev, CSP:** the board's policy is `default-src 'none'`, and `form-action` does not fall back to `default-src`. Add `form-action 'self'` so the policy says where forms may go. Everything else stays as it is.

## 7. Viewed from another machine

A viewer reaches the board through Tailscale Serve or a tunnel when the Host is not 127.0.0.1 or localhost, or when the request carries `X-Forwarded-*` or `Tailscale-*` headers. That viewer sees the waiting cards, but gets no form and no token. In place of the controls, the `.ak` area holds one quiet sentence, `<p class="ak-h">` with no frame and no tag:

- `ask.remote`
  - zh: 這個畫面只能看，不能回答。要回答，請到執行看板的那台電腦上打開看板，或直接回覆 {who}。
  - en: This view is read-only. To answer, open the board on the computer it runs on, or reply to {who} directly.

What changes for that viewer:

- **The six kinds' second-yes sentence is left out:** with no buttons on the card, it would read as if there were something to press.
- **The card's small line goes back to the line of a card without `ask`:** `ask.small` on the project page and `card.reply_to` on the overview, without `ask.open`. When a reply link is configured, `talk.reply` stays.
- **Answered and not-delivered cards show as usual,** including the line to paste: it can be copied on a phone too.

## 8. Phone (390 px)

- Option buttons, "Other" and "Send answer" each take a full row. Every target is at least 44 px high.
- A long option label (up to 40 characters) wraps inside its button.
- The second-yes sentence wraps under its tag.

## 9. Checked

Rendered with `render_ask.py`. Checked in Chrome at 1440 and 390 px, Traditional Chinese and English:
- the project page, the overview and the error states;
- the 403 and 409 pages.

Contrast on the calling fill:
- white text on `call` #b33d0c: 5.4:1;
- `call-ink` #ffe3d6 hint text: about 5.7:1;
- `call` text on the white buttons: 5.4:1;
- the white focus ring against the fill passes 3:1.

`impeccable detect`, compared with the same pages before this design:

- **Fixed in `ask.css`:** the facts labels of an opened waiting card were at 4.0:1. This was already on the board; it shows on any card the user opens. The labels now use `call-ink`, 5.7:1.
- **New and judged false:** three `cramped-padding` findings on the answered cards in the overview. Their `<summary>` carries the same 8 px inset as every other card; the detector measures the `<li>`'s border against the `<details>` inside it.
- **Already on the board before this design:** the stripes, the em dashes and the table edge.
