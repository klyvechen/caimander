# Hub 主機計畫：VM 與 Tunnel

狀態：**ceo 已審過並同意（2026-12-20）；還沒建任何東西。** ADR 0002 第 13 節第 1 項已決定主機（擁有者現有的家裡那台，放在自己的 VM 裡，備案是小型 VPS），附七個條件。本頁寫要建什麼、每步碰到什麼、費用、可能出什麼錯、怎麼退出，以及**審查帶來的決定**（第 6 節）。它不回答 ADR 第 13 節其他未決問題。英文原文是 `hub-vm-tunnel.md`。

## 1. 建什麼、順序、每步在等什麼

| # | 步驟 | 碰到什麼 | 等什麼 |
|---|---|---|---|
| 0 | 談定**重開機與維護時段**（條件 7；第 6 節決定 2），寫進手冊 | 還沒碰任何東西 | 擁有者說「可以動現有主機」 |
| 1 | 建 VM：2 核、2 GB 記憶體、固定大小磁碟（例如 20 GB）、不共用資料夾、不傳剪貼簿或裝置、碰不到 Docker socket（第 6 節決定 4） | 主機上多一台 VM | 擁有者說「可以動現有主機」 |
| 2 | VM 放在**自己的 NAT 網路**；主機防火牆丟棄 VM 到所有私有網段、主機自己位址、以及 tailnet 的流量（第 3 節例外除外）；VM 內用 `deploy/hub/nftables-vm.conf`（只能連 Cloudflare、GitHub、紀錄目標和一個 resolver） | 主機防火牆、VM | 擁有者說「可以動現有主機」 |
| 3 | 裝 VM 系統：長期支援版 OS、自動安全更新、三個系統使用者加 admin 與 backup 使用者、`sshd` 只聽 tailnet 位址（`deploy/hub/sshd-hub.conf`）、帶 tag 的 tailnet 用戶端 | VM | 擁有者說「可以動現有主機」 |
| 4 | 網域與**專屬的 Cloudflare Tunnel**（`deploy/hub/cloudflared.yml`）：Tunnel 是 VM 往外連的連線，家裡路由器不開任何埠 | 網域 DNS、一條 Tunnel | **買好 `caimander.com`** |
| 5 | 程式與設定：`deploy/hub/*.service`、在 **VM 上**產生值的 `env.example`（秘密不經過 repo 或聊天）、nginx、append-only 的紀錄檔（`chattr +a`） | VM | 步驟 3 與 4 |
| 6 | 站外紀錄與備份目標（第 6 節決定 3），憑證只能新增；讀取憑證由擁有者保管 | 雲端儲存 | 擁有者同意費用 |
| 7 | 跑 `docs/runbook/launch-checklist.md` 的檢查和 `docs/runbook/drills.md` 的演練 DR1 到 DR5；結果記在清單裡 | VM | 以上全部 |

**對外開放**要等步驟 7 **和**演練 DR1 到 DR5 都通過（清單另外要求真帳號測試）。在那之前服務不聽任何公開位址（計畫規則 7）；Tunnel 保持未設定，或指向一頁「尚未開放」。

## 2. 主機上現有服務會感覺到什麼

- **資源**：VM 有上限（2 核、2 GB、固定磁碟）。灌爆 hub 最多填滿這些。VM 跑起來的第一週，持續看主機自己的記憶體壓力。
- **網路**：VM 連不到家裡網路、主機、或任何 tailnet 節點（第 3、4 節）；檢查腳本從 VM 內試連鄰居服務、主機、私有位址和 tailnet 主機，清單記下每一個都失敗。
- **重開機**：主機停，VM 就停。啟動順序（appender、web 與 admin、worker 最後）寫在 unit 檔裡，`virsh autostart` 讓它隨主機啟動；計畫外重開後 hub 自己回來，worker 靠分支名稱找回自己的 pull request（SPEC 16.17）。**計畫外重開要立刻通知主機營運者的 pm**（決定 2）。
- **VM 內拿到 root 就能連任何公網位址。** 主機的防護擋私有網段、主機本身、以及除了一個以外的所有 resolver；它沒有重複 VM 的對外白名單（Cloudflare、GitHub、紀錄目標等）。所以在 VM 裡拿到 root 的人，不管 VM 自己的防火牆怎麼寫，都能經主機把資料送到任何公網位址。VM 內的白名單限制的是被打穿的程式，不是 root。
- **沒辦法消除的**：共用硬體仍是**殘餘風險**（ADR 第 13 節）：hypervisor 的漏洞會碰到主機。所以才有獨立小 VPS 當備案，也所以 VM 裡看不到主機其他服務的名稱或路徑。

## 3. 容器與 VM 防火牆共用一台主機（審查時加的）

Docker 和 libvirt 都會寫防火牆規則，彼此可能蓋掉對方。所以：

- **兩個檔，絕不混用。** `deploy/hub/nftables-vm.conf` 只給 VM（第一行寫明絕不可在主機載入：它預設全丟，放到主機會切斷主機自己的服務與容器）。`deploy/hub/nftables-host.nft` 給主機：**自己一張表**（`hub_vm_guard`）、**每條規則都帶 VM 的橋接介面名**、預設 `accept`、**不 flush**；不是 VM 的封包一律不碰，Docker 的鏈與 libvirt 的 NAT 照舊。它的優先順序比 Docker 的鏈前面（數字較小），VM 的丟棄先生效。
- **VM 連主機本身是另一條鏈。** 轉送規則看不到去主機自己位址（它的 SSH、它的服務）的封包。主機檔對 VM 橋接介面有一條 input 鏈：只回應位址租約，其餘丟棄。`deploy/hub/libvirt-network.xml` 設 `dns enable='no'`：否則 libvirt 自己的 resolver 會回答 VM，並經主機問到家裡的 resolver。
- **任何防火牆變更之前**，`deploy/hub/host-guard.sh apply` 會存 `nft list ruleset` 與 `iptables-save` 的帶日期檔（**只供閱讀**），用 `nft -c` 檢查，再載入。**復原是 `host-guard.sh undo`：只刪我們自己的表，其他不動。** 絕不把舊的整份快照載回去：容器每次發佈都會重建、換位址與規則，整份載回會把現在的蓋掉。變更在兩次發佈批次之間做，先經主機上服務的 pm 與 CI/CD 角色同意，復原先在安靜時段試過一次。
- **安裝 libvirt 是獨立一步。** 它會裝套件與服務、加自己的防火牆鏈或表，虛擬網路一啟動還會開 `ip_forward`、建橋接、起 dnsmasq；這些 `host-guard.sh undo` 都退不掉。裝之前和之後記下主機狀態（`deploy/hub/host-snapshot.sh`：橋接、`ip_forward` 與 `br_netfilter` 設定、nft 與 iptables 規則、監聽埠、容器）並比對；libvirt 的 `default` 網路不得啟動，也不得 autostart，只用 hub 自己的網路。
- **防火牆沒確認就自己撤回。** `host-guard.sh apply` 先用 systemd 排好撤回（10 分鐘；SSH 斷線也照樣執行），排不上就什麼都不載入；`host-guard.sh confirm` 才取消。`hub-host-guard.service` 要在 `confirm` 之後才能 enable；libvirtd 要求它、啟動前還會看表在不在（`deploy/hub/libvirtd-after-guard.conf`；表不在時起不來、含 socket 喚起，**建置當天在主機上、還沒有 VM 時必驗；沒過或沒測就不建 VM**）。每條丟棄規則都有 counter，所以在 VM 套自己的防火牆之前，先單獨驗主機防火牆。
- **停手條件：撤回、停止、回報。** 現有服務健康檢查失敗、遠端連線斷過、需要重開主機或進 BIOS。不在現場以外硬修。逐行指令在 `docs/runbook/vm-build-steps.zh-TW.md`；tailnet 的 tag 與規則由使用者本人照 `docs/runbook/tailnet-acl.zh-TW.md` 設定。
- **步驟 1 到 3 每一步之後都檢查現有服務的健康**（各自的健康檢查，以及看一次有什麼在聽）；任何一步讓其中一個不健康，就在下一步開始前用 `host-guard.sh undo` 還原。

## 4. tailnet 不能成為繞過隔離的路（審查時加的）

VM 若加入 tailnet，就能連到上面所有節點，等於繞過和家裡網路的隔離。規則：

- tailnet 的存取規則給 VM **一個 tag**。只允許**擁有者的裝置連到 VM**，而且只到 **22 埠與管理介面**；**另外准還原機器自己的 tag 連 VM 的 22 埠**（它用一條強制指令讀 appender 的紀錄檔，做每日紀錄檢查，見 `docs/runbook/hub-runbook.md` 第 7 節）。**tailnet 的規則只能限到裝置與埠，限不到使用者**：哪個使用者能從哪裡登入由 sshd 管（`deploy/hub/00-hub.conf`：`AllowUsers hub-operator@<擁有者裝置位址> hub-recordread@<還原機位址>`，第二個再加強制指令）。**VM 上的 Tailscale SSH 保持關閉**：開著的話 22 埠由 tailscaled 接手，sshd 的設定不生效。**VM 主動連到任何 tailnet 節點一律拒絕。** 如果站外紀錄目標本身是 tailnet 節點，規則只開**從 VM 到那一個節點的那一個埠**，其他都不開。
- VM 自己的防火牆再重複一次（`deploy/hub/nftables-vm.conf` 除了那個例外，沒有對 tailnet 介面的外送規則）。
- **檢查腳本加一項測試**：從 VM 內連到 tailnet 上的主機**必須失敗**（`hub_service.ops.unreachable` 帶 tailnet 位址）；上線清單 A5 記下結果。

## 5. DNS（審查時加的）

VM **只問一個 resolver**（寫在 `nftables-vm.conf`；其他 53 埠或 DNS-over-TLS 流量都丟棄）。**主機自己的家裡區網 DNS 對 VM 也擋掉**，VM 學不到鄰居的名字。從 VM 內檢查：問到家裡 resolver、查鄰居的名字，都必須失敗。

## 6. 審查的決定（ceo，2026-12-20）

1. **開工條件。** 步驟 0 到 3 等擁有者說可以動現有主機才開始。步驟 4 等買好 `caimander.com`。對外開放等步驟 7 與演練 DR1 到 DR5 都通過。
2. **誰操作、何時。** 主機由 CI/CD 角色操作。建置在白天分兩天做、擁有者在場；**時間只寫在 `docs/runbook/vm-build-steps.zh-TW.md` 開頭的表**。當天的上線批次由主機上服務的 pm 請人暫停。計畫外的重開立刻通知那位 pm。**動主機之前（安裝 libvirt 也算）：** 擁有者在現場、現有服務已手動備份一次。備用遠端路徑不是開工前提，但**擁有者離開現場前必須實測通過**；不通過就 VM 關機、取消自動啟動；防火牆保留。
3. **站外紀錄與備份。** 雲端物件儲存（Cloudflare R2 或 Backblaze B2），金鑰**只能新增**，並**開啟 object lock**，保留期間內物件不能被刪除或覆寫。**讀取與還原金鑰只由擁有者保管**，放在擁有者的密碼管理器，絕不放在 hub 的 VM 上。**費用要擁有者同意。** 不同意的備案：擁有者的另一台機器當紀錄目標，加**離線備份**。
4. **VM 技術。** KVM 搭配 libvirt（qemu）。VM 設為隨主機啟動（`virsh autostart`）。步驟 1 之前，`kvm-ok`（或同等指令）必須顯示主機能跑 KVM，結果寫進清單。

**整體順序（輪到之前主機一律不動；每次重開只驗一種變動，開不起來才知道是誰造成；基礎套件沒有可靠的降版方法）：** 第一天：BIOS 開硬體虛擬化與斷電自動開機 → **第一次重開** → 驗；再只升級安裝 libvirt 會帶升級的基礎套件 → **第二次重開** → 驗 → 使用者改 tailnet 規則（當天沒做完，第二天不裝 libvirt）。第二天：裝 libvirt（此時不得還有要升級的套件）、建 VM → **第三次重開** → 驗收。第三次重開來不及做時，libvirt 帶來的東西全部 mask，7 天內改天做（手冊第 5 節）。

**建置條件：**
- **擋關：** 硬體虛擬化已開（有 `/dev/kvm`）。沒有就停。
- VM 2 核，**且 CPU 權重低於現有服務**（VM 所在的 slice 和 VM 本身都設，再從 cgroup 檔讀回來證明生效）。記憶體固定 2 GB、不超賣；主機可用記憶體低於門檻（由操作者填）就不動工。
- libvirt 安裝前後各記一次 `br_netfilter` 是否載入、FORWARD 政策、`ip_forward`。`br_netfilter` 變成已載入就停手查清楚（橋接流量會經過 iptables，可能影響容器）。
- 先模擬安裝，列出新裝、升級、移除。出現移除，或動到顯示卡驅動、容器引擎、核心，就停。系統基礎套件可能跟著升級：DNS 可能短暫中斷、開機映像可能重建，兩項都做安裝前後檢查；開機映像重建後確認完整，才談下次重開。

還原機的兩個檢查通過時各送心跳（紀錄檢查每天、還原演練每月，心跳服務上各一個檢查項），所以檢查不再跑了會被發現。

## 7. 費用與工時

Cloudflare Tunnel 與 tailnet：這個規模不收費。網域：年費。物件儲存：這種大小的資料庫每月幾美分，加上 object lock 的保留期（建議 35 天，由擁有者決定）。工時：第 1 到 6 步在第 1 節的條件都滿足後約一天，檢查與演練（步驟 7）約兩天；`docs/plans/hub-github-manual-test.md` 的真帳號測試是另一道關，**還沒跑過**。

## 8. 退出

每一步都能單獨復原：停掉並刪除 VM（它的磁碟存著資料庫唯一的一份，所以先確認最新備份）、刪除 Tunnel 與它的 DNS 紀錄、用 `host-guard.sh undo`（第 3 節）移除主機防火牆規則。主機上其他服務一個都沒改，所以不需要復原。安裝 libvirt 帶來的改動逐項退回（`docs/runbook/vm-build-steps.zh-TW.md` 步驟 1）；存下的規則絕不整份載回。

## 9. 仍由擁有者決定的事

步驟 0 到 3 的開工許可；網域的購買；物件儲存的費用與保留期；維護時段（與 pm 談）。這些都不是開發者決定的。

## 10. 靜態站放在同一台 VM（第 6 節之後的決定：不用 GitHub Pages）

網站上線在 `https://caimander.com`，由 VM 的 nginx 提供檔案；投稿系統是 `https://app.caimander.com`，走同一條 Tunnel。**所以首頁上線現在也要等 VM**：需要步驟 0 到 4 和本節，而且 VM 掛掉首頁就跟著斷（見下）。靜態站單獨開放前要通過 `docs/runbook/launch-checklist.md` 的哪幾項，**本節沒有決定**；投稿系統開放前，`cloudflared.yml` 不放它的名稱。

**兩個網域、兩個 server**（`deploy/hub/nginx-hub.conf`）。靜態站那個只讀檔案：不轉發、不帶 cookie。投稿系統的登入 cookie 是 `__Host-`，只綁 `app.caimander.com`、不設 `Domain`。管理介面不經 Tunnel。nginx 不認得的名稱一律 404。

**更新：擁有者放行，VM 自己抓，沒有任何東西往裡推。** 不為 GitHub 開埠、webhook 或自架 runner（公開 repo 的自架 runner 會執行 pull request 的程式）。**放行之前，VM 上不執行那個 commit 的任何程式。**
- `hub-site.timer` 每十分鐘用 `hub-site` 跑更新程式；它只能寫 `/var/www/caimander` 和自己的狀態，讀不到 web、worker、appender 的資料、設定與金鑰。沒有新的放行時，它只向 GitHub 問 `main` 最新的 commit、以及 `.github/workflows/hub.yml` 對它**在 main 上的 push 執行**是否成功；成功而且不是線上版，就把 commit id 記為「等放行」。`hub-site-waiting.service`（使用者 `hub-notify`）通知擁有者：一次，之後一天一次（`HUB_REMIND_HOURS`），送不出去下次再試。
- **放行：** 擁有者用手機以 `hub-approve` 連進來。這個使用者只能跑一個指令（`deploy/hub/00-hub.conf`），不給 shell、不給轉送。畫面只用 GitHub 的回答在 VM 上產生（指名要分支 `refs/heads/main`，之後只用 commit 編號比編號，所以叫 `main` 的標籤回答不了任何事）：commit 編號、標題（標明是提交者寫的，截短、去掉控制字元）、改了哪些檔（檔名的非 ASCII 字元一律跳脫顯示）、CI 結果、比較連結。比較的基準是**你上次放行的 commit**（`hub-approve` 自己的紀錄）；網站回報線上是哪版只當回報顯示，發佈過的建置程式改得到；兩者對不上、或上次放行失敗或還沒處理時，再和前一次放行比較。**凡是不是純內容的一律警告**。退回時反過來比（GitHub 只列較新那一邊多出的東西），列出退回會拿掉什麼；分岔的兩邊都列。前一次放行時列過的改動不會再列。**沒有警告不代表內容無害**：頁面可以把人導到別處，改動仍然要看。每一筆放行都放進新的版本資料夾，重建目前這一版也沒有空窗。（純內容指：`site/` 的頁面、樣式、圖片，不含 `.js`、`.svg`、`site/templates/`；`articles/`、`workflows/` 的文字與資料；`docs/` 的文字與圖片；最上層的 `*.md`、`LICENSE`、`design/faq.json` 以外都算），GitHub 截斷清單也警告。第一次發佈會寫明是第一次並給 commit 連結。更新的 commit 若 CI 還沒過會寫出來。打前 8 碼才記下「放行這一個完整 commit」；直接關掉不記。按下的當下再查一次（還在 main、CI 成功）。紀錄只有 `hub-approve` 能寫；repo 名稱寫在程式裡，要和 `/etc/hub/site.env` 一致。
- **發佈：** `hub-site-approved.path`（或 timer）啟動更新程式：再查 main 仍包含放行的 commit（是祖先或最新；GitHub 答不出來就不動）且 CI 成功，**用 commit id 抓那一個** 進 unit 私有 `/tmp` 裡本輪新建的資料夾、建置、切換 `current`；每一筆新的放行都重新建置，即使網站回報已經是那個版本。放行後才推的東西不看。不在 main、CI 失敗或建不起來（超過 100 MB、裡面有連結）：保留舊版、發失敗通知，不再自動重試，要重新放行。檔案來自 `git archive`，照 commit 自己的 `.gitattributes`；子模組不抓。放行前什麼都不建置，所以沒有「準備好的檔案」會被建置程式改掉。
- **退回上一版：** 同一個畫面列出最近放行過的三個 commit，並說明哪個是退回。沒有別的路；VM 上的管理者可以跑 `sudo -u hub-approve /usr/local/bin/hub-approve`。然後到 Cloudflare 後台清 `caimander.com` 的快取：邊緣可能把較新的頁面留最多 4 小時。
- **不靠 GitHub 的緊急下架**（退回需要 GitHub 有回應、CI 紀錄還在）：在 VM 上以 `hub-operator` 執行 `sudo systemctl stop cloudflared`，再清 Cloudflare 快取。**投稿系統會一起下線。** 恢復：`sudo systemctl start cloudflared`。

**通知。** 放行過但沒發佈成功：同一次放行通知一次，不受其他訊息影響，送不出去下一輪再試（`hub-site-waiting`）。等放行的 commit 通知一次，之後 `HUB_REMIND_HOURS`（24）小時後再一次；換成另一個 commit 時，距上一則至少 `HUB_MIN_MINUTES`（60）分鐘。更新程式本身在放行被拒或建不起來、連續兩輪做不了事、CI 一小時沒跑完時以失敗結束；`hub-site-notify` 發一則，六小時內最多一則。

**GitHub 未登入的上限**是整個家用網路的位址每小時 60 次（那個位址後面的所有東西共用）。更新程式平常每輪 2 次（每小時 12 次），處理放行的那一輪最多 3 次；放行畫面一次最多 18 次（每個比較問兩個方向、兩個基準；次數由測試數出來）。一小時放行一次大約 30 次。被限流時保留舊版，畫面會說約幾分鐘後再試。

**擋得住什麼、擋不住什麼。** **發佈前一定要你本人確認；確認的品質取決於你看了畫面與比較連結。** agent 仍能推 main、讓 CI 通過、做出看起來無害的 commit。擋不住拿到主機 root 的人（主機上在 `docker` 群組的帳號等同 root，動得到 VM 磁碟）、拿到手機並能解鎖的人、登入著 Cloudflare 或網域後台的人。前提：Mac 上沒有這把金鑰、沒有 VM 的 sudo 密碼；畫面知道的全部來自 GitHub 的回答。能合進 `main` 的人能改 `hub.yml` 讓 CI 必過；`.github/` 被改時畫面會警告。建置用 `hub-site` 執行放行過的程式：碰不到 app 的資料、寫不了放行紀錄，但改得了網站自己的檔案、也能留下讓之後建置失敗的東西。**壞 commit 已經發佈：** 放行較早的版本；清 Cloudflare 快取；若是惡意的或建置一直失敗，到 VM 上停 timer 與 path unit、清掉 `/var/lib/hub-site/*` 和 `/var/www/caimander/*`、重新啟動、再放行。紀錄裡若是 GitHub 不認得的編號，那一筆永遠不結案（回 `ci_unknown`），下一次放行會蓋過它。這段期間每一輪都是 3 次請求（每小時 18 次而不是 12；加一次放行畫面約 36 次，仍在 60 以內）。

- **`/opt/hub` 的程式固定在審過的指定 commit，不用 `git pull`**（那會把最新的 main 直接變成伺服器程式，放行工具也包括在內）。首次安裝：`sudo git clone https://github.com/klyvechen/caimander /opt/hub && sudo git -C /opt/hub checkout --detach <SHA>`。更新由使用者執行：`sudo git -C /opt/hub fetch origin`，看 `https://github.com/klyvechen/caimander/compare/<SHA_NOW>...<SHA>`，再 `sudo git -C /opt/hub checkout --detach <SHA>`。確認：`sudo git -C /opt/hub rev-parse HEAD` 是 `<SHA>`、`sudo git -C /opt/hub status --porcelain` 沒有輸出。退回：`checkout --detach <SHA_NOW>`。
- **unit 和 `/usr/local/bin` 的腳本是複製過去的。** `/opt/hub` 換到別的 commit 後，要重裝有變動的那些並記下 commit 編號；`sh /opt/hub/deploy/hub/installed-check.sh`（只讀）會印出目前的 commit 和每個不一樣的副本。
- **網站之前建好的 VM**（第 1 到 9 節的建置）沒有 `hub-approve`：要重裝 `00-hub.conf` 並填手機的 tailnet 位址。不要把 `hub-operator` 鎖在外面：保留現有連線，`sudo cp /etc/ssh/sshd_config.d/00-hub.conf /root/00-hub.conf.bak`，裝新檔，`sudo sshd -t`，`sudo systemctl reload ssh`，**用新的連線確認 `hub-operator` 進得去才關舊連線**；進不去就把備份放回再 reload。最後的救法是主機上 `virsh console`。
- **第一次手動做：** 確認 `/etc/resolv.conf` 指的不是 `127.0.0.53`（用 `deploy/hub/resolv.conf.example`）。`/opt/hub` 照上面。`useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin hub-site`，`hub-notify` 同樣；`useradd --system --user-group --shell /bin/sh --home-dir /var/lib/hub-approve --create-home hub-approve && passwd -l hub-approve`，家目錄與 `.ssh/authorized_keys` 屬於 root、使用者不可寫；`install -d -o hub-approve -g hub-approve -m 0755 /var/lib/hub-approve/records`；`install -d -o hub-site -g hub-site -m 0755 /var/www/caimander`；裝 `git`；把 `deploy/hub/hub-site`、`hub-approve`、`hub-site-notify`、`hub-site-waiting` 裝到 `/usr/local/bin`（0755，root）；填 `/etc/hub/site.env` 與 `site-notify.env`（`deploy/hub/env.example`）；複製各 unit 與 `00-hub.conf`；`systemctl enable --now hub-site.timer hub-site-waiting.timer hub-site-approved.path`。CI workflow 要在 repo 裡（`docs/runbook/github-settings.zh-TW.md`）。
- **手機遺失：** VM 上把它那一行從 `/var/lib/hub-approve/.ssh/authorized_keys` 刪掉（tailnet 也移除那支手機）；新手機產生新金鑰、加一行。這段期間不會發佈任何東西。

**VM 或 Tunnel 掛掉時，首頁會跟著斷。** Cloudflare 邊緣快取能緩一下短暫中斷，但不是保證：沒有規則的話 HTML 不快取、快取隨時可能被丟掉、各地節點各自一份，而且 Cloudflare 文件沒有承諾 Tunnel 斷線時會給舊副本（Always Online 列的是 520 到 527，不含 Tunnel 的 530）。
- **快取規則 1**（Cloudflare 後台，由擁有者設）：當 `http.host eq "caimander.com"`：可快取；Edge TTL 忽略來源標頭、4 小時；Browser TTL 依來源（伺服器給 5 分鐘）。
- **快取規則 2：** 當 `http.host eq "app.caimander.com"`：略過快取。任何快取規則都不得套到投稿系統。
- **更新後舊頁最多留多久：** 邊緣最多 4 小時，加瀏覽器 5 分鐘。VM 上沒有 Cloudflare token、不清快取；擁有者可在後台手動清。
- 後台要關掉，「沒有 cookie、沒有第三方腳本」才成立：Web Analytics 自動插入腳本、Email Address Obfuscation、Rocket Loader、Bot Fight Mode。
- **主站歡迎 AI 爬蟲，投稿系統不歡迎。** 後台針對 `caimander.com`：「封鎖 AI 機器人」與代管 `robots.txt` **都關**（網站自己的 `robots.txt` 由建置產出）；`app.caimander.com` 維持封鎖。新網域的預設值要當場看，不要假設。某個開關只能整個網域一起時：關掉它，另用一條只比對 `http.host eq "app.caimander.com"` 的自訂規則擋 app 的 AI 爬蟲。
- **`www.caimander.com`：** 一筆經 Cloudflare 代理的 DNS 紀錄，加一條轉址到 `https://caimander.com`（保留路徑）的規則。不放進 Tunnel，也不設萬用紀錄。
- **CI 結果看的是整個 workflow**，包含 `nft` 工作（兩個防火牆檔在和 VM 同版本上跑 `nft -c`）：它失敗，網站也不會更新。這個方向安全（保留舊版並通知擁有者），main 上的部署檔壞了本來就該先修；暫時性的失敗（例如裝套件）在 Actions 按重跑即可，不會換程式碼。

### 之後從 Pages 搬到 VM

若網站先開在 Cloudflare Pages（上線清單 J 節）：先用別的方式把 VM 驗完；再刪掉指向 Pages 的 DNS CNAME、到該專案的
Custom domains 移除網域、建立 Tunnel 的紀錄。中間網站可能短暫打不開。
