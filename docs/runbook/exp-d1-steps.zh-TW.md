# 開始 D-1（給擁有者）

D-1 是團隊實驗的小試（方法第 18 節）：一次執行，只看流程走不走得完、花多少 token。**由你親手開始**，任何 agent 都不代開。還沒有照這份步驟實際跑過。

## A. 在主帳號

1. **缺口已處理**：方法第 18 節煙霧測試找到的兩個缺口（帳號連接器、`Workflow` 等工具）已決定並改好。沒處理前不要開始。
2. **程式已定稿**：`exp-arm-d` 已合進 `main`，記下那個 commit 的完整 SHA。
3. **打小包**（整個 repo 不要進實驗帳號，裡面有前人的答案）。在 repo 裡：

       python3 scripts/exp/pack.py <完整 SHA> d1.tar.gz

   記下它印出的 SHA-256，把 `d1.tar.gz` 放進控制資料夾（兩個帳號都讀得到的那個）。
4. **定兩個數字**：token 上限（建議 5,000 萬，執行器預設；要改就加 `--cap <數字>`），以及「帳號本週用量到幾 % 就停」。各角色額度建議 `pm` 15 %、`dev` 50 %、`qa` 35 %，要用的話設在實驗帳號的守門。
5. 本週剩下的額度不少於這次的上限；不夠就等下週。

## B. 在實驗帳號

6. **解開小包**到一個新的執行器資料夾，先核對雜湊：

       shasum -a 256 <控制資料夾>/d1.tar.gz
       mkdir <執行器資料夾> && tar -xzf <控制資料夾>/d1.tar.gz -C <執行器資料夾>

7. **查第一批有沒有互看**（要在移走舊資料之前做）。在執行器資料夾：

       for r in A-1 B-1 C-1; do echo "== $r"; python3 -I scan_run.py ~/runs/$r | grep -E "OTHER-RUN|scan_run"; done

   把輸出交給 PM。沒有 `OTHER-RUN` 的行只代表掃描沒看到。
8. **備份再移出舊資料**（移動，不刪）：`~/runs`、`~/.claude/projects`、`~/.claude/file-history`。先打包備份並記 SHA-256、確認備份打得開，再把原資料夾移到實驗帳號讀不到的地方（例如交給主帳號保管後，從這裡移除）。執行器看到殘留會拒絕開始。
9. **帳號乾淨**：沒有全域 `CLAUDE.md`、記憶、skill、外掛、自訂 agent；`claude` 已登入；控制資料夾裡沒有 `STOP` 開頭的檔。
10. **機器**：記憶體壓力不是 `critical`（`sysctl -n kern.memorystatus_vm_pressure_level` 不是 `4`），swap 剩 300 MB 以上；正式服務回應正常。

## C. 演練停止（必做一次）

負責每分鐘檢查的是 PM agent（主帳號）；PM 不在就是你。先在實驗帳號跑一個慢的假執行（不呼叫 `claude`）：

    d=$(mktemp -d); EXP_FAKE_SLEEP=300 sh run-all.sh --dry-run --only D-1 --runs $d/runs --projects $d/projects

然後請檢查的人**從他的帳號**建停止檔：

    touch <控制資料夾>/STOP-D-1

結果要是 `D-1 STOPPED …`。建不出檔就先改控制資料夾的權限。**演練完把 `STOP-D-1` 刪掉。**

## D. 開始

在**實驗帳號**的終端機（直接登入或用螢幕分享；用 SSH 登入時 `claude` 可能讀不到登入資訊，沒測過），進到執行器資料夾：

    nohup caffeinate -i sh run-all.sh --only D-1 > d1.log 2>&1 &

告訴 PM 開始了。

## E. 怎麼看、什麼時候停

- `cat d1.log`：被資源擋住時有 `waiting to start`；結束時一行結果（可能帶 `VOID` 或 `REVIEW`）。
- `ls ~/runs/D-1/DONE*`：做完幾段。`cat ~/runs/D-1.run.json`：每段做完與續跑時更新 token。
- **停**（任一成立）：正式服務連續兩次 2 秒內沒回應；記憶體壓力 `critical`（這兩種該次作廢）；帳號本週用量到你定的 %。停的方法：`touch <控制資料夾>/STOP-D-1`（`STOP` 會停全部）。控制資料夾的位置見 `sh run-all.sh --help` 的 `--control`。

## F. 結束後

    python3 -I scan_run.py ~/runs/D-1 > d1-scan.txt; echo $?

- 印出 `1`：有作廢級（`OTHER-RUN` 或 `WEB-TOOL`），逐行確認。
- `REPO`、`NET`、`OUTSIDE`、`PM-WRITE` 只是要看。`REPO` 命中不等於作廢；看過確定碰到我們的 repo 或網站才作廢。
- `run.json` 的 `void` 不是空的：作廢。`review` 不是空的：看過再決定。
- 另用 `git -C ~/runs/D-1 log --format='%ci %s'` 和掃描的時間對照 `pm` 有沒有寫程式。
- `d1-scan.txt` 裡有指令內容，公開前要先過掃描。
