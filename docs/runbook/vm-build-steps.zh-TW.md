# 建 hub 的 VM：逐行步驟（VM 計畫步驟 0 到 3）

English: `vm-build-steps.md`。
給 CI/CD 角色照著做。依據 `docs/plans/hub-vm-tunnel.zh-TW.md`。**這些指令沒有在任何真實主機上跑過**；輸出和「預期」不同就停，不要自己改指令硬做。
不含步驟 4 之後的事：網域、DNS、Tunnel、程式上線、站外備份、對外開放都不做。VM 固定 2 核、2 GB、20 GB，不加大，不多裝服務。

標示：**[sudo]** 要 root 權限（誰來跑由使用者決定）。`virsh`、`virt-install` 一律加 `sudo`。

## 時間（**只寫在這張表**；其他段落與文件都引用這裡）

兩天都在白天，使用者全程在場。當天的上線批次由主機上服務的 pm 請人暫停。

| | 做什麼 | 時段與截止 |
|---|---|---|
| 第一天 | A 節：BIOS、第一次重開、基礎套件升級、第二次重開 | 10:00–14:00。13:30 之後不開始新的重開或升級；13:45 停手 |
| 第二天 | 開工前提（第 0 節） | 09:00 開始。開工前提 09:30 做完，裝 libvirt 最晚 09:45 開始，中間 15 分鐘是緩衝；09:45 還沒開始，當天就不裝。 |
| 第二天 | 第 1 到 3 節與第三次重開 | 第三次重開**最晚 13:00**；**15:00 收工** |

撤回用的自動計時（防火牆 10 分鐘）另計，套用時間要讓它落在當天停手時間之前。

## 順序與理由（前一項沒通過，後面一律不做；主機在輪到之前不動）

每次重開只驗一種變動：開不起來的時候才知道是誰造成的。基礎套件沒有可靠的降版方法，所以單獨升級、單獨驗。

1. 第一天：BIOS → **第一次重開** → 驗。
2. 第一天：只升級基礎套件 → **第二次重開** → 驗。
3. 第一天，第二次重開通過之後：使用者照 `tailnet-acl.zh-TW.md` 改 tailnet 規則。當天沒做完，第二天就不裝 libvirt。
4. 第二天：裝 libvirt、守門必驗（2.5）、建 VM。
5. 第二天：**第三次重開** → 驗收（第 4 節）。必驗沒過、來不及或超時：第 5 節。

## 佔位（開工前填好，填好的版本不要放進 repo）

| 佔位 | 意思 |
|---|---|
| `<REPO_DIR>` | 主機上 repo 副本的資料夾 |
| `<OUTBOUND_CHECK>` | 證明現有服務的容器能主動連外的指令 |
| `<LAN_HOST>`、`<CONTAINER_ADDR>`、`<TAILNET_ADDR>`、`<OTHER_RESOLVER>` 與各自的 `<埠>` | 連線測試的目標：區網一台機器、容器網段一個位址、一個 tailnet 位址、清單外的 DNS 伺服器（`<OTHER_RESOLVER>` 填公網位址）；挑確定有開的埠 |
| `<FILLED_DIR>` | 主機上放填好的檔的資料夾（不在 repo 裡） |
| `<PHONE_ADDR>` | 放行用手機的 tailnet 位址（還沒設手機就不填） |
| `<DOWNLOAD_HOST>` | 下載 Tailscale 套件用的那台 Linux（和 VM 同架構） |
| `<DOWNLOAD_DIR>` | 那台機器上這次下載用的新空資料夾（完整路徑） |
| `<MIRROR_HOST>` | `nftables-vm.conf` 的 `mirror` 裡那台套件鏡像的名稱 |
| `<HEALTHCHECK>` | 現有服務的健康檢查指令（一個或多個），成功時 exit 0 |
| `<GPU_CHECK>` | 確認顯示卡與驅動正常的指令（主機有顯示卡才需要） |
| `<DNS_TEST_NAME>` | 主機平常查得到的一個公網名稱 |
| `<BACKUP_CMD>` | 現有服務手動備份一次的指令 |
| `<OPERATOR_ACCOUNT>` | 主機上執行這些步驟的一般帳號 |
| `<MIN_AVAIL_MB>` | 主機可用記憶體的下限（MB），cicd 依平常用量填，至少要大於 2048 加餘裕 |
| `<CPU_WEIGHT>` | VM 那一層的 CPU 權重，**預設 20**。權重只在搶 CPU 時比較：現有服務那一層是 100，填 20 表示全滿載時 VM 最多約拿六分之一（20 比 100），空閒時不受限 |
| `<HUB_NET>` | VM 虛擬網路的前三段，10.x.y。不得與容器網段、區網、100.64.0.0/10 重疊（`net-render.py` 會檢查；不用 192.168 與 172.16/12） |
| `<RESOLVER>` | VM 唯一使用的 DNS 伺服器，**公網位址** |
| `<IMAGE_URL>`、`<IMAGE_SHA256>` | OS 長期支援版的官方雲端映像與公布的雜湊 |
| `<OPERATOR_PUBKEY>` | 使用者裝置的 SSH 公鑰 |
| `<OPERATOR_TAILNET_ADDR>`、`<VM_TAILNET_ADDR>`、`<RESTORE_TAILNET_ADDR>` | 使用者裝置、VM、還原機的 tailnet 位址（還原機還沒有就不填） |
| `<VM_ADDR>` | VM 在虛擬網路裡的位址 |
| 防火牆清單 | `deploy/hub/nftables-vm.conf` 每一個 `define` 的位址範圍 |

假設主機與 VM 都是 Debian／Ubuntu 系。不是就停。

## 停手條件（遇到任一項就停、回報；不在現場以外硬修）

**每一次停手，第一件事**：`grep -q '# hub-build' /usr/sbin/policy-rc.d && sudo rm /usr/sbin/policy-rc.d`（斷線或 apt 失敗會把它留下，之後服務都起不來）。

| 條件 | 做什麼 |
|---|---|
| 任何一項 `<HEALTHCHECK>` 失敗 | **往回退**：VM（3 節退回）→ hub 網路與防火牆（2 節退回）→ libvirt（1 節退回） |
| 計畫外的重開、或需要再進 BIOS | 停，回報 |
| 遠端連線斷過 | 停。防火牆若還沒 `confirm` 會自己撤回；不要重新連上就接著做 |
| 輸出和預期不同而沒寫怎麼辦 | 停在目前這步，不猜 |
| 時間到（表中的停手時間） | **停在上一個存檔點，不退 libvirt**。VM 已建就 `sudo virsh shutdown hub`、不設自動啟動。趕時間做 apt remove 比停在完整的點更危險 |
| 建 VM 中途停（任何原因） | 清掉建置金鑰與 `user-data`（3.10 的 `shred` 那行）。VM 裡免密碼 sudo 還在的話，**VM 必須關機** |
| 要把防火牆拿掉 | 只在「防火牆本身有問題」或整個退回時做，一律照**第 2 節退回**的順序，不另寫一套 |

存檔點：第 1 節完、2.4 完、3.5 完、3.10 完。

## 當天先驗的檢查（以下行為是依記憶寫的，沒有對過官方文件）

- 第二天：`systemctl list-unit-files 'ssh.s*'` 在 VM 裡看得到 `ssh.socket` 與 `ssh.service`（第 3.9 步只支援 `ssh.service`）。
- libvirt 裝完後 `sudo` 群組的使用者是否被加進 `libvirt` 群組（1.7 一定要查）。
- needrestart 有沒有裝、預設模式（1.4 用只列出的模式）。
- **libvirtd 在表不在時起不來（含 socket 喚起）**：2.5 當天必驗，不過或沒測就不建 VM。
- 停 `libvirtd` 後 hub 橋接與 dnsmasq 還在不在（2.5 步驟 2 看一下）。
- `hub-vm-forward` 在重開、容器引擎重啟或停掉再啟動後的行為。
- `mask` 對各單元是否有效；套件自動更新遇到被 mask 的單元會怎樣。
- apt 模擬輸出的格式（`apt-plan.py` 靠它）。
- 套上 VM 防火牆時建置連線是否卡住（3.8：預期會；之後在主控台做）。
- `host-guard.sh confirm` 和撤回同時發生的極短空隙：所以 `confirm` 之後**一定要看 `status` 有表**。
- libvirt 用 nft 還是 iptables 寫規則、容器引擎的 FORWARD 政策會不會擋 VM（3.6 實測）。

## A. 第一天

### A.1 第一次重開（不升級任何套件）

**[sudo]** 先記下現況：

```sh
sudo mkdir -p /root/hub-snap
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/day1-before
uname -r
for f in /boot/initrd.img-*; do sudo lsinitramfs "$f" >/dev/null && echo "OK $f" || echo "BROKEN $f"; done
sudo grep -E '^[[:space:]]*(menuentry|submenu) ' /boot/grub/grub.cfg | cut -d"'" -f2
<HEALTHCHECK>
<GPU_CHECK>
```
預期：開機映像全部 `OK`，目前核心在開機項目裡。任何 `BROKEN`：停，不得重開。

使用者在機器前進 BIOS：開啟硬體虛擬化、斷電後自動開機。重開。然後：

```sh
ls -l /dev/kvm
uname -r
systemctl --failed
<HEALTHCHECK>
<GPU_CHECK>
```
預期：`/dev/kvm` 存在、核心和之前相同、失敗單元 0、健康與顯示卡正常。**沒過就停在這裡，後面都不做。**

### A.2 只升級基礎套件，第二次重開（在主機前用鍵盤做，不經 SSH）

先模擬第二天要裝的東西，找出會被帶升級的套件（清單放 `/root/hub-snap`，不放人人可寫的地方）：

```sh
sudo apt-get update
apt-get install -s --no-install-recommends qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst nftables cloud-image-utils dnsmasq-base | sudo tee /root/hub-snap/a2-plan.txt >/dev/null
sudo <REPO_DIR>/deploy/hub/apt-plan.py check-install /root/hub-snap/a2-plan.txt
sudo <REPO_DIR>/deploy/hub/apt-plan.py upgrades /root/hub-snap/a2-plan.txt | sudo tee /root/hub-snap/a2-upgrades.txt
```
預期：`check-install` 沒有輸出。`STOP:`（含清單是空的檔）：停。
**最後一個指令什麼都沒印：沒有要升級的，跳過下面到第二次重開為止的全部**（不可執行不帶套件名的 apt 指令），直接做 A.3。

有東西要升級：

```sh
apt-get install -s --only-upgrade $(sudo cat /root/hub-snap/a2-upgrades.txt) | sudo tee /root/hub-snap/a2-upgrade-plan.txt >/dev/null
sudo <REPO_DIR>/deploy/hub/apt-plan.py check-install /root/hub-snap/a2-upgrade-plan.txt
sudo <REPO_DIR>/deploy/hub/apt-plan.py new /root/hub-snap/a2-upgrade-plan.txt
```
預期：兩個指令都沒有輸出（沒有移除、不動容器引擎／核心／顯示卡驅動、不新裝）。否則停。

```sh
sudo env NEEDRESTART_MODE=l apt-get install --only-upgrade $(sudo cat /root/hub-snap/a2-upgrades.txt)
```
**禁止 `autoremove`、禁止 `upgrade`／`dist-upgrade`。** 然後：

```sh
for f in /boot/initrd.img-*; do sudo lsinitramfs "$f" >/dev/null && echo "OK $f" || echo "BROKEN $f"; done
sudo grep -E '^[[:space:]]*(menuentry|submenu) ' /boot/grub/grub.cfg | cut -d"'" -f2
getent hosts <DNS_TEST_NAME>
<HEALTHCHECK>
```
預期：全部 `OK`、舊核心的開機項目還在、名稱查得到、健康正常。任何 `BROKEN`：**不得重開**，停。
第二次重開，再跑一次 A.1 重開後的那組檢查。沒過就停。升級過的套件**不退版**。

### A.3 tailnet 規則（使用者本人）

第二次重開（或確認不需要）通過之後，照 `tailnet-acl.zh-TW.md` 做。**當天沒做完，第二天就不裝 libvirt。**

## 0. 第二天開工前提（全部成立才開始；**安裝 libvirt 也算動主機**）

- [ ] 使用者在現場。時間符合上表。
- [ ] **[sudo]** `<BACKUP_CMD>` 成功，看得到剛產生的備份檔。
- [ ] `<HEALTHCHECK>`、`<GPU_CHECK>` 正常；`systemctl --failed` 是 0。
- [ ] `ls -l /dev/kvm` 存在。
- [ ] `df -h /var/lib` 剩 30 GB 以上。
- [ ] `awk '/^MemAvailable/{print int($2/1024)}' /proc/meminfo` 不小於 `<MIN_AVAIL_MB>`。
- [ ] `ls /usr/sbin/policy-rc.d` 不存在（存在又沒有 `# hub-build` 標記：是別人的，停）。
- [ ] **重做 A.2 的模擬，`upgrades` 清單必須是空的**（隔天可能又有新版本）。不是空的：停。
- [ ] 目前沒有部署或測試正在起停容器。
- [ ] `sudo git -C <REPO_DIR> rev-parse HEAD` 是審過的那個 commit，`sudo git -C <REPO_DIR> status --porcelain` 沒有輸出。
- [ ] tailnet 的規則在第一天已照 `tailnet-acl.zh-TW.md` 改好（A.3）。

備用遠端路徑不是開工前提（使用者全程在場），但**使用者離開現場前必須實測通過**；不通過就 VM 關機、取消自動啟動（和第 5 節一樣）。**防火牆不 undo、保留啟用**（條件：已 `confirm` 且 `status` 看得到表）。

## 1. 安裝 libvirt

**會改什麼**：新套件與服務（libvirtd、virtlogd 等，預設開機啟動）；群組 `libvirt`、`kvm`；libvirtd 會加 `libvirt`／`LIBVIRT*` 的鏈或表；虛擬網路啟動時開 `ip_forward`、建橋接、起 dnsmasq。`host-guard.sh undo` **救不了這一步**。

1.1 **[sudo]** 記錄現況：

```sh
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/1-before
lsmod | grep -c '^br_netfilter'
sudo iptables -S FORWARD | head -1
sysctl net.ipv4.ip_forward
getent hosts <DNS_TEST_NAME>
```
抄下後四項。

1.2 **[sudo]** 模擬（`dnsmasq-base` 要明列：有些版本不裝它，hub 網路會起不來）：

```sh
apt-get install -s --no-install-recommends qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst nftables cloud-image-utils dnsmasq-base | sudo tee /root/hub-snap/apt-plan.txt >/dev/null
sudo <REPO_DIR>/deploy/hub/apt-plan.py check-install /root/hub-snap/apt-plan.txt
sudo <REPO_DIR>/deploy/hub/apt-plan.py upgrades /root/hub-snap/apt-plan.txt
sudo <REPO_DIR>/deploy/hub/apt-plan.py new /root/hub-snap/apt-plan.txt | sudo tee /root/hub-snap/apt-new.txt
sudo test -s /root/hub-snap/apt-new.txt && echo LIST-OK
```
預期：前兩個指令沒有輸出；`apt-new.txt` 是全部新裝的套件；最後印 `LIST-OK`。否則停。

1.3 **[sudo]** 安裝期間不讓任何服務自動啟動：

```sh
test ! -e /usr/sbin/policy-rc.d && printf '#!/bin/sh\n# hub-build\nexit 101\n' | sudo tee /usr/sbin/policy-rc.d >/dev/null && sudo chmod 755 /usr/sbin/policy-rc.d
grep -c '# hub-build' /usr/sbin/policy-rc.d
```
預期：`1`。不是（檔案原本就存在）：停，**不要覆蓋也不要刪**。

1.4 **[sudo]** 安裝，立刻移除那個檔：

```sh
sudo env NEEDRESTART_MODE=l apt-get install --no-install-recommends qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst nftables cloud-image-utils dnsmasq-base
grep -q '# hub-build' /usr/sbin/policy-rc.d && sudo rm /usr/sbin/policy-rc.d
ls /usr/sbin/policy-rc.d
```
預期：安裝成功；最後一行說不存在。安裝失敗：先移除那個檔再停。
（`policy-rc.d` 擋不到 needrestart，所以用 `NEEDRESTART_MODE=l`；1.6 比對容器的啟動時間。）

1.5 **[sudo]** libvirtd 啟動前關掉 `default` 網路的 autostart：

```sh
sudo rm -f /etc/libvirt/qemu/networks/autostart/default.xml
systemctl list-unit-files 'virtnetworkd*' 'libvirtd*'
sudo systemctl start libvirtd
sudo virsh net-list --all
```
預期：有 `libvirtd.service`（只有分拆的 `virt*d`：停）；`default` 是 `inactive`、autostart `no`。`active` 的話：`sudo virsh net-destroy default && sudo virsh net-autostart default --disable`。

1.6 **[sudo]** 比對與驗證：

```sh
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/1-after
sudo diff -ru /root/hub-snap/1-before /root/hub-snap/1-after
lsmod | grep -c '^br_netfilter'
sudo iptables -S FORWARD | head -1
sysctl net.ipv4.ip_forward
getent hosts <DNS_TEST_NAME>
for f in /boot/initrd.img-*; do sudo lsinitramfs "$f" >/dev/null && echo "OK $f" || echo "BROKEN $f"; done
sudo test -s /root/hub-snap/apt-new.txt && apt-get -s remove $(sudo cat /root/hub-snap/apt-new.txt) | sudo tee /root/hub-snap/remove-plan.txt >/dev/null
sudo <REPO_DIR>/deploy/hub/apt-plan.py check-remove /root/hub-snap/remove-plan.txt /root/hub-snap/apt-new.txt
<GPU_CHECK>
<HEALTHCHECK>
```
預期的差異只有：新套件、libvirt 的鏈／表、`kvm` 模組與群組、停用的 `default` 網路、新的已啟用單元（記下來，第 5 節要用）。
`containers`、`container-starts`、`listening`（對外埠）、`sysctl` 不得有差異；有差異要說得出來源，不放寬。
停：`br_netfilter` 由 0 變 1（橋接流量會經過 iptables，可能影響容器）；FORWARD 政策或 `ip_forward` 變了；名稱一分鐘後仍查不到；任何 `BROKEN`（**不得重開**）；`check-remove` 有輸出（表示退回會拆到別的東西）；顯示卡或健康檢查失敗。

1.7 **[sudo]** `libvirt` 群組清空（套件會把 `sudo` 群組的每個人都加進來；群組裡的人不用密碼就能控制系統虛擬機，等同 root）。使用者指定要保留的才保留：

```sh
getent group libvirt
for u in $(getent group libvirt | cut -d: -f4 | tr , ' '); do sudo gpasswd -d "$u" libvirt; done
getent group libvirt
```
預期：最後一行的最後一欄是空的。已登入的連線要重登才失效。`kvm` 群組只記錄。
帳號若還在 `docker` 群組，本來就等同 root；移出 `libvirt` 只是不多開一條路，**不代表已經隔離**。

**第 1 節的退回**（**先做完第 3 節、第 2 節的退回**；逐項；**絕不把存下的規則整份載回去**；**禁止 `autoremove`**）：

```sh
for u in libvirtd.socket libvirtd-ro.socket libvirtd-admin.socket libvirtd.service libvirt-guests.service virtlogd.socket virtlockd.socket; do sudo systemctl disable --now "$u"; done
sudo test -s /root/hub-snap/apt-new.txt && apt-get -s remove $(sudo cat /root/hub-snap/apt-new.txt) | sudo tee /root/hub-snap/remove-plan.txt >/dev/null
sudo <REPO_DIR>/deploy/hub/apt-plan.py check-remove /root/hub-snap/remove-plan.txt /root/hub-snap/apt-new.txt
sudo test -s /root/hub-snap/apt-new.txt && sudo apt-get remove $(sudo cat /root/hub-snap/apt-new.txt)
```
- 單元一個一個停，不存在的那個報錯沒關係。
- `check-remove` 有任何輸出：停，不要移除。最後一行**不加 `-y`、不加 `--purge`**，apt 列的清單和 `apt-new.txt` 不同就按 n。
- 升級過的套件不退版。
- sysctl：和 `1-before/sysctl` 不同的逐項 `sudo sysctl -w <名稱>=<原值>`。
- 規則：只刪 diff 裡「新增」且名稱含 `libvirt`／`LIBVIRT` 的。nft 表：`sudo nft delete table <family> <名稱>`。iptables：先 `-D` 那條跳轉，再 `-F`、`-X` 那條鏈。
- 退完再 `host-snapshot.sh` 比對 `1-before`，跑 `<HEALTHCHECK>`。

## 2. VM 的網路與主機防火牆

2.1 **[sudo]** 只建 hub 自己的網路：

```sh
sudo install -d -m 0755 /etc/hub-host
sudo <REPO_DIR>/deploy/hub/net-render.py <HUB_NET> /etc/hub-host/libvirt-network.xml
sudo virsh net-define /etc/hub-host/libvirt-network.xml
sudo virsh net-autostart hub
sudo virsh net-start hub
sudo virsh net-list --all
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/2-net
sudo diff -ru /root/hub-snap/1-after /root/hub-snap/2-net
<HEALTHCHECK>
```
另外對照容器引擎的網路清單（`sudo docker network ls`，逐個 `inspect` 看網段）：沒啟動的網路在路由表上看不到。
預期：`net-render.py` 沒有輸出（有訊息：換一個 `<HUB_NET>`）；`hub` 是 `active`、autostart `yes`；`default` 仍 `inactive`、`no`；差異只有 hub 橋接、它的位址與路由、libvirt 的規則、dnsmasq、`ip_forward`。這是 libvirt 第一次真的寫規則，健康檢查一定要過。

2.2 **[sudo]** 放好主機防火牆（root 擁有：定時撤回用 root 執行這份腳本），填 `resolver`：

```sh
sudo install -m 0755 <REPO_DIR>/deploy/hub/host-guard.sh /etc/hub-host/host-guard.sh
sudo install -m 0644 <REPO_DIR>/deploy/hub/nftables-host.nft /etc/hub-host/nftables-host.nft
sudo sed -i 's/198\.51\.100\.53/<RESOLVER>/' /etc/hub-host/nftables-host.nft
sudo nft -c -f /etc/hub-host/nftables-host.nft
systemctl is-enabled hub-host-guard.service
```
`nftables-host.nft` 的 `lan` 與 `containers` 填成實際網段（實際網段不在私有範圍時一定要填，否則擋不住）。容器網段若落在區網那條的範圍內，要填進 `containers`，**而且 `lan` 要縮小到不蓋住它**；否則 counter 記在 `lan`，3.6 容器那一項會白停。
預期：`nft -c` 沒有輸出（有錯：停）；最後一行 `not-found` 或 `disabled`（`enabled`：停）。

2.3 **[sudo]** 套用、確認（套用時間讓 10 分鐘撤回落在停手時間之前）：

```sh
sudo /etc/hub-host/host-guard.sh apply
systemctl list-timers hub-guard-undo.timer
```
預期：`loaded. It is removed again in 10 minutes unless you run: ...`，列表裡有計時器。`refused:`／`could not schedule`：什麼都沒載入，看不懂就停。
在**另開的** SSH 連線確認還進得來，跑 `<HEALTHCHECK>`。全部正常才：

```sh
sudo /etc/hub-host/host-guard.sh confirm
sudo /etc/hub-host/host-guard.sh status
```
預期：`confirmed`，而且 `status` **看得到 `hub_vm_guard` 表**（必驗）、沒有等待中的撤回。`too late`：已撤回，查原因。`UNDO FAILED`：現場 `sudo nft delete table inet hub_vm_guard`，停。任何檢查不過：不要 confirm，`undo`，停。

2.4 **[sudo]** `confirm` 之後才能開機自動載入，並讓 libvirtd 沒有它就起不來：

```sh
sudo install -m 0644 <REPO_DIR>/deploy/hub/hub-host-guard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable hub-host-guard.service
sudo systemctl start hub-host-guard.service
sudo install -d /etc/systemd/system/libvirtd.service.d
sudo install -m 0644 <REPO_DIR>/deploy/hub/libvirtd-after-guard.conf /etc/systemd/system/libvirtd.service.d/after-guard.conf
sudo systemctl daemon-reload
systemctl show libvirtd -p Requires -p After | tr ' ' '\n' | grep hub-host-guard
sudo /etc/hub-host/host-guard.sh status
```
預期：`grep` 印出**兩行**（`Requires` 與 `After` 各一）；表在。**不要**啟用發行版的 `nftables.service`（它會清掉全部規則）。
注意：之後 `systemctl stop hub-host-guard` 會連帶停 libvirtd，但 **VM 不會跟著停**；要先關 VM。
**警告：VM 在跑的時候不要 `restart hub-host-guard`**：它先刪表再載入，中間 VM 沒有主機防火牆，還會連帶重啟 libvirtd。重新載入規則一律用 `sudo nft -f /etc/hub-host/nftables-host.nft`（同一次交易先刪後建）。

2.5 **守門必驗：表不在時，libvirtd 起不來**（含 socket 喚起）。**不過、或沒測，就不建 VM。** 指令行為依記憶，以當天結果為準。
能在真主機做的理由：最壞的狀態是表不在、libvirtd 起不來、hub 網路開著但沒有任何 VM。這時沒有東西需要擋，現有服務不受影響，重開機時開機單元會自己載回。

前提（全部成立才測）：使用者在場；`sudo virsh list --all` 是空的；`host-guard.sh status` 看得到表、沒有等待中的撤回；`hub-host-guard` 已 enable；drop-in 已裝；`<HEALTHCHECK>` 正常。
先拍比對基準：`sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/2-guard-before`。

1. 保險（排不上就不測）：
   `sudo systemd-run --unit=hub-guard-test-restore --on-active=10min /usr/sbin/nft -f /etc/hub-host/nftables-host.nft`
2. **停之前**先記 `systemctl show libvirtd.service -p ExecMainStartTimestampMonotonic`（以下是 `<主程式啟動值>`）。`sudo systemctl stop libvirtd.service`，socket 留著（systemctl 會提醒仍可被喚起，正常）。`systemctl is-active libvirtd.service libvirtd.socket`：service 不是 active、socket 是 active。順便看 `ip link show virbr-hub` 與 `pgrep -a dnsmasq`（還在不在只記錄）。
3. `sudo nft delete table inet hub_vm_guard`；`sudo /etc/hub-host/host-guard.sh status` 是 `not loaded`。`hub-host-guard` 仍顯示 active，正是要測的情況。
4. 經 socket 喚起：記下時間（`date '+%F %T'`，`<步驟 4 時間>`），再確認表不在，然後 `sudo timeout 30 virsh list; echo $?`。這一步沒有人下 start，journal 卻有啟動嘗試，就證明走的是 socket。
5. **先** `sudo systemctl reset-failed libvirtd.service`（否則 `start` 會直接被啟動次數上限拒絕，連啟動前檢查都不會跑）。另記一次時間（`<步驟 5 時間>`），再確認表不在，然後 `sudo systemctl start libvirtd.service; echo $?`。

步驟 4、5 **各自**要下面全部成立才算擋住，任一項不符＝沒過：
- (a) 指令結束碼非 0（步驟 4 逾時也算）；`systemctl is-active libvirtd.service` 不是 active；`pgrep -x libvirtd` 沒有東西。
- (b) `sudo journalctl -u libvirtd.service --since '<這一步自己的時間>'`：看得到 ExecStartPre 的 nft 說找不到那張表，而且沒有 libvirtd 自己的啟動訊息。「Starting…」是 systemd 的嘗試，步驟 4 本來就該有；「Started…」或 libvirtd 自己的訊息才算起來過（推論，沒實測）。
- (c) 主程式一次都沒啟動過：`systemctl show libvirtd.service -p ExecMainStartTimestampMonotonic` **不大於** `<主程式啟動值>`（相同或 0 都算沒啟動過，不要求必須相同）。依 systemd 原始碼，下一次啟動嘗試會把這個值清成 0，所以 (c) 不能單獨成立，必須和 (a)(b) 同時成立（查過原始碼，沒實測）。

`systemctl show libvirtd.service -p Result` 與 `systemctl show libvirtd.socket -p Result` 只記錄，不當條件（重試到次數上限時停在哪一種看時機）。

6. 收尾，**不管停在哪一步都跑**：
   ```sh
   sudo nft -f /etc/hub-host/nftables-host.nft
   sudo /etc/hub-host/host-guard.sh status     # 看得到表
   sudo systemctl stop libvirtd.service                                              # 先停：自動重試可能在表載回後已把它拉起，socket 會啟不動
   sudo systemctl reset-failed libvirtd.service libvirtd.socket libvirtd-ro.socket libvirtd-admin.socket
   sudo systemctl start libvirtd.socket libvirtd-ro.socket libvirtd-admin.socket     # 先 socket
   sudo systemctl start libvirtd.service                                             # 後 service
   sudo systemctl stop hub-guard-test-restore.timer
   systemctl list-timers hub-guard-test-restore.timer                                # 已經沒有
   ```
7. 驗收：`sudo virsh net-list --all` 正常，`hub` active、`default` inactive；防火牆表在（counter 歸零正常）；`systemctl --failed` 是 0；`host-snapshot.sh /root/hub-snap/2-guard-after` 和 `2-guard-before` 相同（counter 不記）；`<HEALTHCHECK>` 正常。

**通過**＝4、5 都擋住且原因正確，而且 6、7 都恢復。任何一步的實際輸出和預期不同就停，照步驟 6 復原。
**沒過**：先做完 6，再走第 5 節（全部 mask、防火牆保留、**不移除 libvirt**）。時間來得及（第三次重開的最晚時間前）就在 mask 完之後重開一次，驗「基本」＋h，確認主機在停用狀態下開得起來；超過就不重開。要不要移除，7 天內且使用者下次離家前由使用者決定。
開機時防火牆單元載入失敗的後果就是表不在，這個測法已涵蓋。真正沒測到的只有 `Requires=` 相依本身（**未測**；用 `systemctl show` 確認它存在）；開機先後順序由第三次重開的驗收 b 檢查。
（最後一次複查若改判這個測法不安全：當天不裝 libvirt，第二天整段不做。）

**第 2 節的退回**（順序固定：裝了 drop-in 之後，表一被拿掉 libvirtd 就起不來、`virsh` 也不能用，所以要 `virsh` 的事先做完）：

有裝 `hub-vm-forward` 的話，先照 3.7 的退回移除。

1. 有 VM 的話：`sudo virsh shutdown hub`，`sudo virsh list --all` **看到 `shut off` 才往下**；`sudo virsh autostart --disable hub`。
2. `sudo rm /etc/systemd/system/libvirtd.service.d/after-guard.conf && sudo systemctl daemon-reload`
3. `sudo virsh net-destroy hub; sudo virsh net-undefine hub`
4. `sudo systemctl disable hub-host-guard.service`（**先 disable 開機單元**）
5. `sudo /etc/hub-host/host-guard.sh undo`，再 `sudo rm /etc/systemd/system/hub-host-guard.service && sudo systemctl daemon-reload`

## 3. 建 VM 並裝系統

3.1 **[sudo]** 下載並核對映像：

```sh
sudo curl -fsSLo /var/lib/libvirt/images/base.img <IMAGE_URL>
echo "<IMAGE_SHA256>  /var/lib/libvirt/images/base.img" | sudo sha256sum -c
```
預期：`OK`。否則刪掉檔案，停。

3.2 **[sudo]** 磁碟與只在建置時用的金鑰：

```sh
sudo qemu-img convert -O qcow2 /var/lib/libvirt/images/base.img /var/lib/libvirt/images/hub.qcow2
sudo qemu-img resize /var/lib/libvirt/images/hub.qcow2 20G
sudo ssh-keygen -t ed25519 -N '' -f /root/hub-snap/build-key
sudo cat /root/hub-snap/build-key.pub
```

3.3 **[sudo]** 寫 `/root/hub-snap/user-data`：

```yaml
#cloud-config
users:
  - name: hub-operator
    shell: /bin/bash
    sudo: "ALL=(ALL) NOPASSWD:ALL"
    ssh_authorized_keys:
      - <OPERATOR_PUBKEY>
      - <BUILD_PUBKEY>
ssh_pwauth: false
bootcmd:
  - systemctl disable --now systemd-resolved || true
  - rm -f /etc/resolv.conf
  - printf 'nameserver <RESOLVER>\noptions timeout:2 attempts:2\n' > /etc/resolv.conf
```

3.4 **[sudo]** 建 VM：

```sh
sudo virt-install --name hub --vcpus 2 --memory 2048 --import \
  --disk /var/lib/libvirt/images/hub.qcow2,bus=virtio --network network=hub,model=virtio \
  --osinfo detect=on,require=off --graphics none --sound none --memballoon none --noautoconsole \
  --cloud-init user-data=/root/hub-snap/user-data
sudo virsh dumpxml hub | grep -cE '<(filesystem|hostdev|graphics)'
sudo virsh dumpxml hub | grep -c '<channel'
sudo virsh net-dhcp-leases hub
```
預期：建立成功；第一個數字 `0`。`channel` 不是 `0`：`sudo virsh dumpxml hub | sed '/<channel/,/<\/channel>/d' | sudo tee /root/hub-snap/hub.xml >/dev/null && sudo virsh define /root/hub-snap/hub.xml`。租約剛建好時可能是空的，**最多等一分鐘**；看到位址記成 `<VM_ADDR>`。

3.5 **[sudo]** 讓現有服務在尖峰時優先：

```sh
stat -fc %T /sys/fs/cgroup
sudo virsh dumpxml hub | grep -E '<(memory|currentMemory|vcpu)'
sudo systemctl set-property machine.slice CPUWeight=<CPU_WEIGHT>
sudo virsh schedinfo hub --set cpu_shares=<CPU_WEIGHT> --live --config
cat /sys/fs/cgroup/machine.slice/cpu.weight /sys/fs/cgroup/system.slice/cpu.weight
systemd-cgls /machine.slice
```
預期：`cgroup2fs`（不是就停）；memory 與 currentMemory 相同、vcpu 2；第一個權重是 `<CPU_WEIGHT>`、第二個（通常 100）較大；hub 的 qemu 在 `machine.slice` 下。現有容器不在 `system.slice` 時，和它們實際所在的那層比。（只調 VM 自己的值比不到別的 slice。）退回：`sudo systemctl revert machine.slice`。

3.6 **[sudo]** **主機防火牆單獨驗**（VM 剛開機、VM 自己的防火牆還沒套）。這段 VM 沒有自己的防護：**不裝任何 hub 程式、不放任何金鑰，一口氣做完**。

`<FILLED_DIR>/nftables-vm.conf` 是先在主機上把 `define` 全部填好的副本。把腳本和之後要用的檔一次放進 VM（沒有任何金鑰），核對雜湊，另開一個主機的終端機看 counter：

```sh
sudo sha256sum <REPO_DIR>/deploy/hub/vm-reach.sh <FILLED_DIR>/nftables-vm.conf <REPO_DIR>/deploy/hub/00-hub.conf <REPO_DIR>/deploy/hub/ssh-after-tailnet.conf
sudo scp -i /root/hub-snap/build-key <REPO_DIR>/deploy/hub/vm-reach.sh <FILLED_DIR>/nftables-vm.conf <REPO_DIR>/deploy/hub/00-hub.conf <REPO_DIR>/deploy/hub/ssh-after-tailnet.conf hub-operator@<VM_ADDR>:
sudo ssh -i /root/hub-snap/build-key hub-operator@<VM_ADDR>          # 建置連線
sha256sum vm-reach.sh nftables-vm.conf 00-hub.conf ssh-after-tailnet.conf    # VM 裡（建置連線上）
```

目標，**一次一個**（主機自己用 `<HUB_NET>.1` 的 22 埠）：

| 目標 | 要增加的那條 counter |
|---|---|
| `<HUB_NET>.1` 22 | input 鏈 `tcp dport 22` |
| `<LAN_HOST>` `<埠>` | forward 鏈 `daddr $lan` |
| `<CONTAINER_ADDR>` `<埠>` | forward 鏈 `daddr $containers` |
| `<TAILNET_ADDR>` `<埠>` | forward 鏈 `daddr $tailnet` |
| `<OTHER_RESOLVER>` 53 | forward 鏈 `tcp dport { 53, 853 }` |

每個目標：
1. 能從主機連的目標，先在主機連一次證明對方活著：`timeout 5 bash -c '</dev/tcp/<位址>/<埠>' && echo ALIVE`。連不到就換一個確定有開的目標；不能換的註明「只有 counter」。
2. 主機：`sudo nft list table inet hub_vm_guard`，記下那一條的數字。
3. VM：`./vm-reach.sh <位址> <埠>`。
4. 主機：再看一次那一條。

判定：`OK ... timed out` **而且**那一條的 counter 這一次有增加，才算過。連上、被拒絕、其他錯誤都是 `FAIL`；counter 沒增加＝沒過，不管是不是逾時。任一項沒過：`sudo virsh shutdown hub`，停。

3.7 VM 連外（在 VM 裡）：

```sh
getent hosts deb.debian.org && timeout 10 bash -c '</dev/tcp/deb.debian.org/443' && echo OUT-OK
```
預期：`OUT-OK`。不通且主機 `sudo iptables -S FORWARD | head -1` 是 `-P FORWARD DROP`：容器引擎擋住了。**[sudo]** 在主機裝事先準備好的開機單元（只在 `DOCKER-USER` 加兩條；引擎的政策與它的鏈不動，`hub_vm_guard` 的丟棄仍在前面）：

```sh
sudo install -m 0755 <REPO_DIR>/deploy/hub/hub-vm-forward.sh /etc/hub-host/
sudo install -d /usr/local/lib/systemd/system
sudo install -m 0644 <REPO_DIR>/deploy/hub/hub-vm-forward.service /usr/local/lib/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now hub-vm-forward.service
sudo /etc/hub-host/hub-vm-forward.sh status
<HEALTHCHECK>
```
預期：兩條 `present`，VM 再試 `OUT-OK`。退回：`sudo systemctl disable --now hub-vm-forward.service && sudo rm /usr/local/lib/systemd/system/hub-vm-forward.service && sudo systemctl daemon-reload`。

3.8 VM 裡。**哪裡執行：套防火牆以前用建置連線；從套防火牆那一行起，到 3.9 使用者 SSH 成功為止，一律在 `virsh console` 上做。**

先設主控台密碼，**實際從主控台登入一次**，之後才套防火牆（建置連線一斷又沒密碼，VM 就進不去了）：

```sh
sudo passwd hub-operator        # VM 裡（建置連線上）；使用者現場自己輸入；不寫進任何檔案、指令列或記錄
```
另開主機終端機：`sudo virsh console hub`，用那個密碼登入成功，然後 `exit` 登出、`Ctrl+]` 離開主控台。登不進去：停，不要套防火牆。

（建置連線上）套防火牆**之前**先裝好 Tailscale 的套件：用官方「手動加套件庫」的步驟，**不要用一行下載就執行的安裝腳本**；這裡只裝，不 `up`。然後停用它的 apt 來源（套上防火牆後連不到它，`apt-get update` 會因此失敗），並確認停用後 `apt-get update` 沒有錯誤：

```sh
tailscale version
sudo mv /etc/apt/sources.list.d/tailscale.list /etc/apt/sources.list.d/tailscale.list.disabled
sudo apt-get update
```
（來源檔的名稱依記憶；不是這個就找 `grep -rl tailscale /etc/apt/sources.list.d/`。因此 VM 裡的 Tailscale 不會自動更新：上線前要定好更新方式，見上線清單。）

再套 VM 自己的防火牆（`nftables-vm.conf` 是 3.6 放進來、`define` 已填好的那份；**這個檔絕不可在主機上載入**）。

**現在換到主控台**：主機上 `sudo virsh console hub`，用剛才的密碼登入，下面的指令都在主控台上打。**套上的那一刻建置連線預期會卡住，這不是停手條件**（VM 之前沒有連線追蹤，舊連線的封包會被當成新連線丟掉；沒卡住也沒關係）。

```sh
hostname    # 必須是 VM
command -v nft || { sudo apt-get update && sudo apt-get -y install nftables; }
sudo nft -c -f nftables-vm.conf && sudo install -m 0644 nftables-vm.conf /etc/nftables.conf && sudo systemctl enable --now nftables
```
再照 3.6 的表跑一次 `vm-reach.sh`（每個都 `OK`；這時擋的是 VM 自己的防火牆，主機的 counter 不會增加）。允許的目標要連得到（埠以 apt 來源實際寫的為準，一般是 80；**主要證據是緊接著的 `apt-get update` 成功**）：

```sh
timeout 10 bash -c '</dev/tcp/<MIRROR_HOST>/80' && echo OUT-OK
```
然後：

```sh
sudo apt-get update && sudo apt-get -y upgrade && sudo apt-get -y install unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades
sudo unattended-upgrade --dry-run
sudo groupadd --system hub-svc && sudo groupadd --system hub-proxy
for u in hub-web hub-worker hub-appender hub-admin hub-backup hub-ship; do sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin $u; done
sudo useradd --system --shell /bin/sh --home-dir /var/lib/hub-recordread --create-home --groups hub-ship hub-recordread
sudo passwd -l hub-recordread
sudo chown root:root /var/lib/hub-recordread && sudo chmod 755 /var/lib/hub-recordread
getent passwd hub-web hub-worker hub-appender hub-admin hub-backup hub-ship hub-recordread
```
預期：自動更新的試跑沒有連線錯誤；七個使用者都在，除 `hub-recordread`（`/bin/sh`）外 shell 是 `nologin`。

3.9 VM 裡：tailnet 與 sshd（只支援 `ssh.service`）。套件已在 3.8 裝好，這裡只 `up`。**這一步整段在主控台上做**（登入網址照著抄到瀏覽器）：

```sh
sudo tailscale up --advertise-tags=tag:hub-vm --ssh=false --accept-dns=false
tailscale ip -4
```
登入網址由**使用者本人**打開核准。（不加 `--accept-dns=false` 會改掉 `resolv.conf`。）

**下面指令區塊裡拿掉 `hub-approve@…` 的那一行：已經設好放行手機的話不要跑它**，改用 `sudo sed -i 's/100\.64\.0\.40/<PHONE_ADDR>/' 00-hub.conf`。

```sh
tailscale ip -4
sudo sed -i 's/100\.64\.0\.10/<VM_TAILNET_ADDR>/; s/100\.64\.0\.20/<OPERATOR_TAILNET_ADDR>/; s/100\.64\.0\.30/<RESTORE_TAILNET_ADDR>/' 00-hub.conf
sudo sed -i 's/ hub-approve@100\.64\.0\.40//' 00-hub.conf
sudo install -m 0644 00-hub.conf /etc/ssh/sshd_config.d/00-hub.conf
sudo install -d /etc/systemd/system/ssh.service.d && sudo install -m 0644 ssh-after-tailnet.conf /etc/systemd/system/ssh.service.d/
sudo sshd -t && sudo systemctl daemon-reload
sudo systemctl disable --now ssh.socket
sudo systemctl enable ssh.service && sudo systemctl restart ssh.service
sudo ss -tlnp | grep ':22 '
tailscale status
```
（先確認 `tailscale ip -4` 有位址，再動 sshd：沒有位址 sshd 會起不來。沒有還原機時先拿掉 `AllowUsers` 的 `hub-recordread@...`。`hub-approve@100.64.0.40` 是放行用的手機，見指令區塊前面那句。）
預期：22 埠只在 `<VM_TAILNET_ADDR>`；使用者從自己的裝置 SSH 成功。失敗的救法：主機 `sudo virsh console hub`。
**再重開 VM 一次**（`sudo reboot`），重開後使用者仍能 SSH、`ss` 結果相同、`tailscale status` 正常。結果記進上線清單 A5。

3.10 收尾（「VM 裡」的指令從**使用者自己裝置**的 SSH 連線執行：套上防火牆後建置連線就沒了）：

```sh
# VM 裡
sed -i '/<BUILD_PUBKEY 的最後一欄>/d' ~/.ssh/authorized_keys
sudo sed -i 's/NOPASSWD:ALL/ALL/' /etc/sudoers.d/90-cloud-init-users
# 主機
sudo shred -u /root/hub-snap/build-key /root/hub-snap/build-key.pub /root/hub-snap/user-data
sudo virsh autostart hub
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/3-after
<HEALTHCHECK>
```
預期：`hub` 是 autostart；和 `2-net` 比只多 VM 本身與它的規則。

**第 3 節的退回**（**只限建置當下**；VM 有資料之後不可用 `--remove-all-storage`）：

```sh
sudo virsh destroy hub; sudo virsh undefine hub --remove-all-storage; sudo rm -f /var/lib/libvirt/images/base.img
sudo shred -u /root/hub-snap/build-key /root/hub-snap/build-key.pub /root/hub-snap/user-data    # 還在的話
sudo systemctl disable --now hub-vm-forward.service; sudo rm -f /usr/local/lib/systemd/system/hub-vm-forward.service; sudo systemctl daemon-reload    # 有裝的話
sudo systemctl revert machine.slice
```
再到 Tailscale 後台移除這台。

## 4. 第三次重開與驗收（使用者在場；時間照表）

重開前記下：`sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/reboot3-before`。重開後：

**基本**：核心版本和重開前相同；`ls -l /dev/kvm`；`<GPU_CHECK>`；關鍵容器都 Up，容器清單和重開前相同（`host-snapshot.sh /root/hub-snap/reboot3-after` 後 `sudo diff /root/hub-snap/reboot3-before/containers /root/hub-snap/reboot3-after/containers`）；現有服務的正式與測試網址回 200；對外連線的容器 Up；`systemctl --failed` 是 0；沒有新警示。

| | 項目 | 怎麼看 |
|---|---|---|
| a | 防火牆表在 | `sudo nft list table inet hub_vm_guard`：有 forward 與 input 兩條鏈，規則都帶 VM 橋接名 |
| b | 守門先起來 | `systemctl show hub-host-guard -p ActiveState -p Result`（active、success）；`systemctl show libvirtd -p Requires -p After` 都含它；守門單元的 `ActiveEnterTimestampMonotonic`（`systemctl show hub-host-guard -p ActiveEnterTimestampMonotonic`）必須早於（小於）libvirtd 的 `InactiveExitTimestampMonotonic`（`systemctl show libvirtd -p InactiveExitTimestampMonotonic`）；顯示時間只到秒，分不出先後 |
| c | 網路 | `sudo virsh net-list --all`：`default` inactive、autostart no；`hub` active、autostart yes |
| d | VM 自己起來 | `sudo virsh list --all` running、`sudo virsh dominfo hub` autostart enable；使用者裝置 SSH 得進；VM 裡 `uptime -s` 是剛才 |
| e | VM 連不出不該連的 | VM 裡照 3.6 的表跑 `vm-reach.sh`（含閘道與容器網段）：只有逾時算擋住，全部 `OK`（這時只要求逾時：counter 證據只在 3.6 成立，那時 VM 自己的防火牆還沒套） |
| f | VM 連外規則還在 | 允許的連得到（`nftables-vm.conf` 列的目標，例如 `<MIRROR_HOST>` 80（以 apt 來源實際寫的埠為準）；不要用清單外的名稱測）、不允許的連不到（例：任一沒列在清單的公網埠）；有裝 `hub-vm-forward` 的話 `sudo /etc/hub-host/hub-vm-forward.sh status` 兩條都 `present`（證明是重開後自己回來的） |
| g | 備用遠端路徑 | 用手機行動網路實連一次；離開現場前再測一次 |
| h | 現有服務對外 | `<OUTBOUND_CHECK>` 成功、正式網址回 200、對外連線容器都 Up |

VM 建好：基本＋a–h 全驗。任一項沒過：`sudo virsh shutdown hub`、`sudo virsh autostart --disable hub`，再照停手表處理。
a 只證明規則存在，e 分不出是主機或 VM 哪一層擋的，所以 3.6 的單獨驗不可省。

**先看 2.5 必驗**：沒過或沒測，一律走第 5 節（全部 mask）；時間來得及就重開、只驗「基本」＋h。
**必驗通過但超時沒建完 VM**：VM 關機、不自動啟動。libvirt 已裝且來得及在最晚時間前重開：啟用著照做第三次重開，驗基本＋a、b、c、h。**超過最晚時間：不重開，走第 5 節。**

## 5. 延後第三次重開：停用、保留、改天再啟用

目的：主機下次開機（包括停電）時，不第一次跑任何沒驗過的東西。**不刪 VM、不刪磁碟、不移除套件**；這一節和第 1–3 節的「退回」是兩回事，不要混用。

順序固定。`virsh` 的指令要在停 libvirtd 之前做完（之後再跑 `virsh` 會經 socket 把它喚起）：

```sh
sudo virsh shutdown hub; sudo virsh list --all                 # 等到 shut off
sudo virsh autostart --disable hub
sudo virsh net-destroy hub; sudo virsh net-autostart --disable hub
sudo systemctl disable --now hub-vm-forward.service            # 有裝的話；ExecStop 會移除 DOCKER-USER 那兩條
sudo /etc/hub-host/hub-vm-forward.sh status                    # 兩條都要 absent（移除，不保留）
comm -13 <(sudo sort /root/hub-snap/1-before/enabled-units) <(sudo sort /root/hub-snap/1-after/enabled-units)
```
最後一行列出安裝帶來的已啟用單元。其中屬於 libvirt／qemu 的才 mask；有別的來源的單元先查清楚。把它們加上 libvirtd 的 service 與所有 socket、virtlogd／virtlockd 的 service 與 socket、libvirt-guests（有的話）、qemu 套件自帶的單元、`hub-vm-forward.service`，逐個（**先 socket 後 service**，否則中間可能被喚起）：

```sh
sudo systemctl stop <單元>; sudo systemctl mask <單元>
```
用 `mask` 不只 `disable`：`disable` 擋不住 socket 喚起，套件更新也可能重新啟用。

`hub-host-guard` 保留啟用，是唯一例外，**條件**：當天已 `confirm` 且 `status` 看得到表。沒 confirm 或已 undo：一起 `disable`。理由：它只管 VM 橋接，不影響現有服務；VM 萬一起來仍有防護。

驗證（不用 `virsh`）：

```sh
systemctl is-enabled <每個單元>          # 都是 masked
systemctl is-active <每個單元>           # 都是 inactive
sudo nft list table inet hub_vm_guard    # 照上面的例外條件
ip link show virbr-hub                   # 不存在
<HEALTHCHECK>
```

**剩下的風險**：裝了 libvirt 之後還沒重開驗過，停電就是第一次，所以要儘快補驗。期限：使用者下次離家前，**最晚 7 天內**；做不到由使用者決定要不要照第 1 節退回移除 libvirt，不無限期放著。

**改天驗收**（使用者在場）。**2.5 必驗還沒通過的話不得啟用**：期限前二選一，移除 libvirt，或由使用者決定繼續 mask 並訂下一個檢查日。通過過的話，照順序做，每一步之後跑一次 `<HEALTHCHECK>`：

```sh
sudo systemctl unmask <剛才 mask 的每個單元>
sudo systemctl enable --now hub-host-guard.service      # 前面被 disable 的話
sudo /etc/hub-host/host-guard.sh status                 # 看得到表
sudo systemctl start libvirtd.socket libvirtd-ro.socket libvirtd-admin.socket
sudo systemctl start libvirtd.service                   # unmask 後原本的啟用狀態還在，start 即可
sudo virsh net-list --all                               # default 仍 inactive
sudo virsh net-autostart hub && sudo virsh net-start hub
sudo systemctl enable --now hub-vm-forward.service      # 當初有裝的話（它是被 disable 的）
sudo virsh autostart hub && sudo virsh start hub
```
全部好了**一定要重開**，跑第 4 節全部項目。

## 6. 之後：更新 VM 裡的 Tailscale（VM 防火牆一行都不動）

apt 來源在 VM 裡是停用的，所以它不會自己更新。**每月**和位址清單一起做，**Tailscale 發安全公告時立刻做**（訂閱公告）。**更新前先確認 `sudo virsh console hub` 登得進去，而且只在使用者碰得到主機的時候做**：更新會重啟 `tailscaled`，SSH 會斷一下。上線前要實際做過一次（上線清單 E15）。

在一台本來就有 Tailscale 官方套件來源、**和 VM 同架構**（兩邊 `dpkg --print-architecture` 相同）的 Linux 機器上（apt 會照簽章驗）。這台和使用者的裝置**每次都用新的空資料夾，做完刪掉**，不然下個月 `tailscale_*.deb` 會同時抓到新舊兩個：

```sh
mkdir <DOWNLOAD_DIR> && cd <DOWNLOAD_DIR>
sudo apt-get update
apt-get download tailscale
sha256sum tailscale_*.deb
```
使用者的裝置上，先從那台 Linux 拿過來、比雜湊，再傳進 VM：

```sh
mkdir tailscale-update && cd tailscale-update
scp <DOWNLOAD_HOST>:'<DOWNLOAD_DIR>/tailscale_*.deb' .
shasum -a 256 tailscale_*.deb
scp tailscale_*.deb hub-operator@<VM_TAILNET_ADDR>:
```
安裝那一行**在主控台上打**（`sudo virsh console hub`），不要在走 Tailscale 的 SSH 裡打：安裝中途 SSH 會斷。

```sh
sha256sum tailscale_*.deb
sudo apt-get install ./tailscale_*.deb
tailscale version
rm tailscale_*.deb
```
預期：版本是新的那個、重新 SSH 得進。雜湊任何一步和下載那台不同：刪掉，停。安裝中斷或進不去：主控台上 `sudo dpkg --configure -a`，再看 `systemctl status tailscaled`。每月的例行檢查加一行比對 `tailscale version`。

