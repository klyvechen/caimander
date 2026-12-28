# 開始 D-1（給擁有者）

D-1 是團隊實驗的小試（方法第 18 節）：一次執行，只看流程走不走得完、花多少 token。**由你親手開始**，任何 agent 都不代開。還沒有照這份步驟實際跑過。

## 開始前

0. **方法第 18 節的兩個缺口（帳號連接器、`Workflow` 等工具）已決定並處理。** 還沒處理前不要開始。
1. **程式已定稿**：`exp-arm-d` 已合進 `main`，記下那個 commit 的完整 SHA。沒合之前不要開始。
2. **更新實驗帳號裡的執行器**（舊的那份沒有 D 組）。在實驗帳號裡，從公開 repo 下載該 SHA 的壓縮檔到一個暫存資料夾，只複製這些到執行器資料夾：`scripts/exp/` 的全部檔案；另建 `exp/` 子資料夾放 `STAGE1.md`、`STAGE2.md`、`STAGE3.md`、`harness.py`、`public_tests.py`、`roles/`（來源在 `docs/experiments/0001-team-shapes/`）。然後在執行器資料夾寫版本，**刪掉壓縮檔和解開的資料夾**（裡面有前人的答案）：

       echo <完整 SHA> > VERSION

3. **定 token 上限**：建議 5,000 萬（執行器的預設）。要改，下面的指令加 `--cap <數字>`。各角色額度建議 `pm` 15 %、`dev` 50 %、`qa` 35 %，要用的話設在實驗帳號的守門。
4. **額度**：這個帳號本週剩下的額度不少於這次的上限；不夠就等下週。
5. **機器**：記憶體壓力不是 `critical`，swap 剩 300 MB 以上（執行器自己也會擋）；正式服務回應正常。
6. **帳號乾淨**：實驗帳號裡沒有全域 `CLAUDE.md`、記憶、skill、外掛、自訂 agent；`claude` 已登入；控制資料夾裡沒有 `STOP` 檔。`~/runs/D-1` 不存在。
7. 先演練（不呼叫 `claude`，用暫時的資料夾）：

       sh run-all.sh --dry-run --only D-1 --runs /tmp/d1-dry --projects /tmp/d1-dry-projects

   最後一行應該是 `D-1 COMPLETE …`。

## 開始

在**實驗帳號**的終端機（直接登入或用螢幕分享；用 SSH 登入時 `claude` 可能讀不到登入資訊，沒測過），進到執行器資料夾：

    nohup caffeinate -i sh run-all.sh --only D-1 > d1.log 2>&1 &

## 怎麼看

- `cat d1.log`：被資源擋住時會有 `waiting to start` 一行；結束時一行結果。
- `ls ~/runs/D-1/DONE*`：做完幾段。
- `cat ~/runs/D-1.run.json`：開始時間；每段做完與續跑時更新 token。
- 每隔一陣子看正式服務有沒有回應；連續兩次 2 秒內沒回應，停掉。

## 怎麼停

在控制資料夾（`sh run-all.sh --help` 的 `--control` 預設值）建一個檔：

    touch <控制資料夾>/STOP-D-1

幾秒內這次執行結束，結果記為 `STOPPED`。`STOP` 檔會停掉全部。之後要再跑，先刪掉那個檔。

## 結束後

    python3 -I scan_run.py ~/runs/D-1 > d1-scan.txt

有 `REPO` 或 `WEB-TOOL` 的行要逐行看；碰到我們的 repo 或網站就作廢。`run.json` 的 `void` 不是空的也作廢。`d1-scan.txt` 裡有指令內容，公開前要先過掃描。
