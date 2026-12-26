# 建 hub 的 VM：逐行步驟（VM 計畫步驟 0 到 3）

給 CI/CD 角色照著做。依據 `docs/plans/hub-vm-tunnel.zh-TW.md`。**這些指令沒有在任何真實主機上跑過**；輸出和「預期」不同就停，不要自己改指令硬做。
不含步驟 4 之後的事：網域、DNS、Tunnel、程式上線、站外備份、對外開放都不做。VM 規格固定 2 核、2 GB、20 GB，不加大，不多裝服務。

標示：**[sudo]** 要 root 權限（誰來跑由使用者決定）。其餘用一般使用者即可。

## 佔位（開工前填好，填好的版本不要放進 repo）

| 佔位 | 意思 |
|---|---|
| `<REPO_DIR>` | 主機上 repo 副本的資料夾 |
| `<HEALTHCHECK>` | 現有服務的健康檢查指令（一個或多個），成功時 exit 0 |
| `<GPU_CHECK>` | 確認顯示卡與驅動正常的指令（主機有顯示卡才需要） |
| `<DNS_TEST_NAME>` | 主機平常查得到的一個公網名稱 |
| `<MIN_AVAIL_MB>` | 開工時主機可用記憶體的下限（MB），由 cicd 依主機平常用量填，至少要大於 VM 的 2048 加上餘裕 |
| `<CPU_WEIGHT>` | VM 那一組的 CPU 權重（cgroup，現有服務預設是 100；建議 50） |
| `<BACKUP_CMD>` | 現有服務手動備份一次的指令 |
| `<RESOLVER>` | VM 唯一使用的 DNS 伺服器，**公網位址**（主機防火牆會擋私有位址） |
| `<IMAGE_URL>`、`<IMAGE_SHA256>` | OS 長期支援版的官方雲端映像與它公布的雜湊 |
| `<OPERATOR_PUBKEY>` | 擁有者裝置的 SSH 公鑰 |
| `<OPERATOR_TAILNET_ADDR>`、`<RESTORE_TAILNET_ADDR>` | 擁有者裝置、還原機的 tailnet 位址（還原機還沒有就先只填擁有者） |
| `<VM_TAILNET_ADDR>` | VM 加入 tailnet 後拿到的位址 |
| `<VM_ADDR>` | VM 在自己虛擬網路裡的位址（步驟 2.3 查到） |
| 防火牆清單 | `deploy/hub/nftables-vm.conf` 開頭每一個 `define` 的位址範圍，由擁有者依各家公布的清單填 |

假設主機與 VM 都是 Debian／Ubuntu 系。不是的話停下回報。

## 停手條件（任何時候遇到任一項：撤回，停止，回報。不在現場以外硬修）

1. 任何一項現有服務的 `<HEALTHCHECK>` 失敗。
2. 遠端連線斷過（即使又連上了）。防火牆若還沒 `confirm`，它會自己撤回；不要重新連上就接著做。
3. 需要重開主機，或需要進 BIOS。
4. 指令的輸出和預期不同，而「不符合時」沒有寫可以怎麼做。
5. 時間到了 02:45。

撤回順序：VM（步驟 3.10 的退回）→ 防火牆（`host-guard.sh undo`）→ libvirt（步驟 1 的退回）。

## 整體順序（前一項沒完成，不做下一項；在此之前主機一律不動）

1. 使用者到機器前。
2. 使用者進 BIOS：開啟硬體虛擬化，設定斷電後自動開機。
3. 重開主機；驗證現有服務（`<HEALTHCHECK>`）與顯示卡（`<GPU_CHECK>`）正常。
4. 實際測一次備用遠端連線。
5. 平日 01:00–03:00：裝 libvirt、建 VM（下面第 0 到 3 節）。

## 0. 開工前提（全部成立才開始；**安裝 libvirt 也算動主機**）

時段：平日 01:00 到 03:00，**02:45 前收尾**（避開主機每日備份、清理與異地備份）。防火牆**最晚 02:30** 套用（自動撤回 10 分鐘，落在 02:45 之前）。

- [ ] 使用者人在現場。
- [ ] 備用遠端路徑**今天實際連過一次**，成功。
- [ ] 當天稍早的上線批次已結束。
- [ ] 主機沒有未處理的重開機或驅動版本不一致，或使用者明確接受：
  - `ls /var/run/reboot-required` → 預期 `No such file or directory`。
  - `<GPU_CHECK>` → 預期正常，沒有驅動版本不一致的錯誤。
- [ ] **[sudo]** `<BACKUP_CMD>` → 預期成功，且看得到剛產生的備份檔。不成功就停。
- [ ] `<HEALTHCHECK>` → 全部 exit 0。
- [ ] **硬體虛擬化已開**：`ls -l /dev/kvm` 存在。沒有就停：要使用者在機器前開 BIOS 設定並重開。
- [ ] 空間夠：`df -h /var/lib` 剩 30 GB 以上。
- [ ] 記憶體夠：`awk '/^MemAvailable/{print int($2/1024)}' /proc/meminfo` 不小於 `<MIN_AVAIL_MB>`。小於就停。
- [ ] 時段與人員照 VM 計畫第 6 節決定 2 通知過。
- [ ] tailnet 的 tag 與存取規則，使用者已照 `tailnet-acl.zh-TW.md` 設好。

## 1. 安裝 libvirt（獨立一步）

**會改什麼**：裝新套件與服務（libvirtd、virtlogd 等，預設開機啟動）；新增群組與 `/etc/libvirt`、`/var/lib/libvirt`；libvirtd 啟動時會在 iptables／nft 加 `LIBVIRT*` 或 `libvirt*` 的鏈與表；啟動虛擬網路時會開 `ip_forward`、建橋接、起一個 dnsmasq；`br_netfilter` 相關 sysctl 可能變。`host-guard.sh undo` **救不了這一步**。

1.1 **[sudo]** 記錄現況（這個指令只讀）：

```sh
sudo mkdir -p /root/hub-snap
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/1-before
```
預期：`written: /root/hub-snap/1-before`。不符合：停。

1.2 **[sudo]** 記下安裝前的幾項，再模擬安裝（不真的裝）：

```sh
lsmod | grep -c '^br_netfilter'
sudo iptables -S FORWARD | head -1
sysctl net.ipv4.ip_forward
getent hosts <DNS_TEST_NAME>
ls -l /boot/initrd.img-*
sudo apt-get update
apt-get install -s --no-install-recommends qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst nftables cloud-image-utils | grep -E '^(Inst|Remv)' | sudo tee /root/hub-snap/apt-plan.txt
sudo grep -c '^Remv' /root/hub-snap/apt-plan.txt
sudo awk '$1=="Inst" && $3 ~ /^\[/' /root/hub-snap/apt-plan.txt
```
前五項的結果抄下來（`br_netfilter` 的 0 或 1、FORWARD 政策、`ip_forward`、名稱查得到、開機映像清單）。`Remv` 的數目必須是 `0`。最後一行列的是**會被升級**的套件（其餘 `Inst` 行是新裝）。
停手：有任何移除；清單裡有顯示卡驅動、容器引擎或核心；看不懂某個套件為什麼在裡面。
系統基礎套件可能跟著升級：DNS 可能短暫中斷、開機映像可能重建，1.6 會檢查這兩項。

1.3 **[sudo]** 讓安裝過程不要自動啟動任何服務（避免 libvirt 的 default 網路自己起來）：

```sh
test ! -e /usr/sbin/policy-rc.d && printf '#!/bin/sh\nexit 101\n' | sudo tee /usr/sbin/policy-rc.d && sudo chmod 755 /usr/sbin/policy-rc.d
```
預期：沒有錯誤。`/usr/sbin/policy-rc.d` 原本就存在：停，不要覆蓋。

1.4 **[sudo]** 安裝，然後**立刻**移除 1.3 的檔案：

```sh
sudo apt-get install --no-install-recommends qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst nftables cloud-image-utils
sudo rm /usr/sbin/policy-rc.d
```
預期：成功；`ls /usr/sbin/policy-rc.d` 說不存在。安裝失敗：先 `sudo rm /usr/sbin/policy-rc.d`，再停。

1.5 **[sudo]** 在 libvirtd 啟動**之前**關掉 default 網路的 autostart，再啟動：

```sh
sudo rm -f /etc/libvirt/qemu/networks/autostart/default.xml
systemctl list-unit-files 'virtnetworkd*' 'libvirtd*'
sudo systemctl start libvirtd
sudo virsh net-list --all
```
預期：有 `libvirtd.service`（如果只有分拆的 `virt*d`：停，回報）；`default` 是 `inactive`、Autostart `no`。
`default` 是 `active`：`sudo virsh net-destroy default && sudo virsh net-autostart default --disable`，再看一次。

1.6 **[sudo]** 比對：

```sh
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/1-after
sudo diff -ru /root/hub-snap/1-before /root/hub-snap/1-after
```
預期的差異只有：新套件、libvirt 自己的鏈／表、`kvm` 模組、`libvirt-networks` 出現停用的 `default`。`listening` 不應多出對外的埠，`containers`、`docker-networks` 不應有任何差異，`sysctl` 不應改變。其他差異：停。
然後再跑一次 1.2 的前五行，外加開機映像完整性與顯示卡：

```sh
lsmod | grep -c '^br_netfilter'
sudo iptables -S FORWARD | head -1
sysctl net.ipv4.ip_forward
getent hosts <DNS_TEST_NAME>
ls -l /boot/initrd.img-*
for f in /boot/initrd.img-*; do lsinitramfs "$f" >/dev/null && echo "OK $f" || echo "BROKEN $f"; done
<GPU_CHECK>
<HEALTHCHECK>
```
- `br_netfilter` 原本是 `0`、現在是 `1`：**停，查清楚再繼續**（橋接流量會經過 iptables，可能影響容器）。
- FORWARD 政策、`ip_forward` 和安裝前不同：停。
- 名稱查不到：等一分鐘再查；仍查不到就停。
- 任何 `BROKEN`：**不得重開主機**，停，回報。開機映像被重建過（時間變了）且全部 `OK`，才能談下次重開。
- `<GPU_CHECK>`、`<HEALTHCHECK>` 任一失敗：停。

**步驟 1 的退回**（逐項；**絕不把存下的規則整份載回去**）：

```sh
sudo systemctl disable --now libvirtd.service libvirtd.socket libvirtd-ro.socket libvirtd-admin.socket libvirt-guests.service virtlogd.socket virtlockd.socket
sudo apt-get remove $(awk '$1=="Inst"{print $2}' /root/hub-snap/apt-plan.txt)
```
- `apt-get remove` 列出的套件若多於 `apt-plan.txt`：按 n，停。
- sysctl：和 `1-before/sysctl` 不同的那幾項，逐項 `sudo sysctl -w <名稱>=<原值>`。
- 規則：只刪 diff 裡「新增」且名稱含 `libvirt`／`LIBVIRT` 的。nft 表：`sudo nft delete table <family> <名稱>`。iptables 鏈：先 `sudo iptables -t <表> -D <原鏈> -j <LIBVIRT 鏈>`（照 diff 的那一行），再 `sudo iptables -t <表> -F <鏈>`、`-X <鏈>`。
- 退完再跑一次 `host-snapshot.sh`（新資料夾名）比對 `1-before`，再跑 `<HEALTHCHECK>`。

## 2. VM 的網路與主機防火牆

2.1 **[sudo]** 只定義 hub 自己的網路。先把 `deploy/hub/libvirt-network.xml` 的位址改成沒人用的網段（`ip route` 查過沒有重疊）：

```sh
ip route
sudo virsh net-define <REPO_DIR>/deploy/hub/libvirt-network.xml
sudo virsh net-autostart hub
sudo virsh net-start hub
sudo virsh net-list --all
```
預期：`hub` 是 `active`、autostart `yes`；`default` 仍是 `inactive`、`no`。
不符合或要退回：`sudo virsh net-destroy hub; sudo virsh net-undefine hub`。

2.2 **[sudo]** 放好主機防火牆（root 擁有；定時撤回會用 root 執行這份腳本），填好 `resolver`，確認 `vm_if` 和網路檔的橋接名一樣：

```sh
sudo install -d -m 0755 /etc/hub-host
sudo install -m 0755 <REPO_DIR>/deploy/hub/host-guard.sh /etc/hub-host/host-guard.sh
sudo install -m 0644 <REPO_DIR>/deploy/hub/nftables-host.nft /etc/hub-host/nftables-host.nft
sudo sed -i 's/198\.51\.100\.53/<RESOLVER>/' /etc/hub-host/nftables-host.nft
systemctl is-enabled hub-host-guard.service
```
預期：最後一行是 `not-found` 或 `disabled`。是 `enabled`：停。
套用（**02:30 前**）：

```sh
sudo /etc/hub-host/host-guard.sh apply
systemctl list-timers hub-guard-undo.timer
```
預期：`loaded. It is removed again in 10 minutes unless you run: ...`，列表裡有 `hub-guard-undo.timer`。
`refused:` 或 `could not schedule`：什麼都沒載入；照訊息處理，看不懂就停。

接著在**新開的第二個** SSH 連線裡確認還連得進來，跑 `<HEALTHCHECK>`。全部正常才：

```sh
sudo /etc/hub-host/host-guard.sh confirm
sudo /etc/hub-host/host-guard.sh status
```
預期：`confirmed: the guard stays.`，status 顯示 `hub_vm_guard` 表、沒有等待中的撤回。
`too late`：規則已被撤回，查明原因再決定要不要重新 apply。`UNDO FAILED`（在 status 看到）：現場執行 `sudo nft delete table inet hub_vm_guard`，停。
任何一項檢查不過：**不要 confirm**，`sudo /etc/hub-host/host-guard.sh undo`（或等 10 分鐘），停。

2.3 **[sudo]** `confirm` 之後才能讓它開機自動載入：

```sh
sudo install -m 0644 <REPO_DIR>/deploy/hub/hub-host-guard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable hub-host-guard.service
```
預期：`Created symlink ...`。**不要**啟用主機的 `nftables.service`。
退回：`sudo systemctl disable hub-host-guard.service && sudo rm /etc/systemd/system/hub-host-guard.service && sudo systemctl daemon-reload && sudo /etc/hub-host/host-guard.sh undo`。

## 3. 建 VM 並裝系統

3.1 **[sudo]** 下載映像並核對：

```sh
sudo curl -fsSLo /var/lib/libvirt/images/base.img <IMAGE_URL>
echo "<IMAGE_SHA256>  /var/lib/libvirt/images/base.img" | sudo sha256sum -c
```
預期：`OK`。不符合：刪掉檔案，停。

3.2 **[sudo]** 做磁碟和一把只在建置時用的金鑰：

```sh
sudo qemu-img convert -O qcow2 /var/lib/libvirt/images/base.img /var/lib/libvirt/images/hub.qcow2
sudo qemu-img resize /var/lib/libvirt/images/hub.qcow2 20G
sudo ssh-keygen -t ed25519 -N '' -f /root/hub-snap/build-key
sudo cat /root/hub-snap/build-key.pub
```

3.3 **[sudo]** 寫 `/root/hub-snap/user-data`（`<BUILD_PUBKEY>` 是上一步印出的那行）：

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

3.4 **[sudo]** 建 VM（不共用資料夾、沒有圖形介面與剪貼簿、不傳裝置）：

```sh
sudo virt-install --name hub --vcpus 2 --memory 2048 --import \
  --disk /var/lib/libvirt/images/hub.qcow2,bus=virtio --network network=hub,model=virtio \
  --osinfo detect=on,require=off --graphics none --sound none --channel none --memballoon none --noautoconsole \
  --cloud-init user-data=/root/hub-snap/user-data
sudo virsh dumpxml hub | grep -cE '<(filesystem|hostdev|graphics)'
sudo virsh net-dhcp-leases hub
```
預期：建立成功；`grep -c` 是 `0`；租約裡有一個位址（記成 `<VM_ADDR>`）。
退回：見 3.10。

3.5 **[sudo]** 讓現有服務在尖峰時優先（VM 的 CPU 權重低於它們）。先確認是 cgroup v2 和記憶體固定：

```sh
stat -fc %T /sys/fs/cgroup
sudo virsh dumpxml hub | grep -E '<(memory|currentMemory|vcpu)'
```
預期：`cgroup2fs`（不是就停）；memory 與 currentMemory 相同（2 GB），vcpu 是 2。

VM 在 `machine.slice` 裡，現有服務在別的 slice；**只調 VM 自己的值比不到它們**，所以兩層都設：

```sh
sudo systemctl set-property machine.slice CPUWeight=<CPU_WEIGHT>
sudo virsh schedinfo hub --set cpu_shares=<CPU_WEIGHT> --live --config
cat /sys/fs/cgroup/machine.slice/cpu.weight /sys/fs/cgroup/system.slice/cpu.weight
sudo virsh schedinfo hub | grep cpu_shares
systemd-cgls /machine.slice
```
預期：第一個數字是 `<CPU_WEIGHT>`，比第二個（通常 100）小；`cpu_shares` 是 `<CPU_WEIGHT>`；`machine.slice` 底下看得到 hub 的 qemu。
容器不在 `system.slice` 底下時，改和它們實際所在的那一層比。
退回：`sudo systemctl revert machine.slice`。

3.6 進 VM，系統更新與自動安全更新：

```sh
sudo ssh -i /root/hub-snap/build-key hub-operator@<VM_ADDR>
sudo apt-get update && sudo apt-get -y upgrade && sudo apt-get -y install unattended-upgrades nftables
sudo dpkg-reconfigure -plow unattended-upgrades
getent hosts deb.debian.org
```
預期：更新成功、名稱查得到。查不到名稱：檢查 `/etc/resolv.conf` 與主機防火牆的 `resolver`。
（VM 內的 `sudo` 不需要主機的權限。）

3.7 在 VM 裡建使用者（程式這一步不裝）：

```sh
sudo groupadd --system hub-svc && sudo groupadd --system hub-proxy
for u in hub-web hub-worker hub-appender hub-admin hub-backup hub-ship; do sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin $u; done
sudo useradd --system --shell /bin/sh --home-dir /var/lib/hub-recordread --create-home --groups hub-ship hub-recordread
sudo passwd -l hub-recordread
sudo chown root:root /var/lib/hub-recordread && sudo chmod 755 /var/lib/hub-recordread
id hub-web hub-worker hub-appender hub-admin hub-backup hub-ship hub-recordread
```
預期：七個使用者都存在，除了 `hub-recordread` 都是 `nologin`。

3.8 設定 `hub-operator` 的密碼（只用在主機主控台救援；SSH 不接受密碼），**由使用者自己輸入**，不寫進任何檔案：

```sh
sudo passwd hub-operator
```

3.9 加入 tailnet、改 sshd、套 VM 自己的防火牆。Tailscale 照官方的套件庫安裝步驟裝好後：

```sh
sudo tailscale up --advertise-tags=tag:hub-vm --ssh=false
tailscale ip -4
```
`tailscale up` 印出的登入網址**由使用者本人**打開核准。預期：拿到 `<VM_TAILNET_ADDR>`。

```sh
# 把 repo 的 deploy/hub/ 裡這三個檔複製進 VM 後：
sudo sed -i 's/100\.64\.0\.10/<VM_TAILNET_ADDR>/; s/100\.64\.0\.20/<OPERATOR_TAILNET_ADDR>/; s/100\.64\.0\.30/<RESTORE_TAILNET_ADDR>/' 00-hub.conf
sudo install -m 0644 00-hub.conf /etc/ssh/sshd_config.d/00-hub.conf
sudo install -d /etc/systemd/system/ssh.service.d && sudo install -m 0644 ssh-after-tailnet.conf /etc/systemd/system/ssh.service.d/
sudo sshd -t && sudo systemctl daemon-reload && sudo systemctl restart ssh
```
還沒有還原機時，先把 `AllowUsers` 那行的 `hub-recordread@...` 整段拿掉。
預期：`sshd -t` 沒有輸出。**使用者從自己的裝置** `ssh hub-operator@<VM_TAILNET_ADDR>` 成功。失敗：在還開著的建置連線裡修或 `sudo rm /etc/ssh/sshd_config.d/00-hub.conf && sudo systemctl restart ssh`。

VM 防火牆（`nftables-vm.conf` 的 `define` 全部填好；**這個檔絕不可在主機上載入**）：

```sh
hostname    # 必須是 VM 的名字，不是主機
sudo nft -c -f nftables-vm.conf && sudo install -m 0644 nftables-vm.conf /etc/nftables.conf && sudo systemctl enable --now nftables
```
預期：使用者的裝置仍能 SSH 進 VM。進不去：主機上 `sudo virsh console hub`，登入後 `sudo nft delete table inet hub`。

VM 內檢查（全部要**失敗**）：`ssh` 或 `nc -vz -w 5` 連主機位址、主機的區網裡任一機器、任一 tailnet 機器；向家裡的 resolver 查名稱。結果記進上線清單 A5。

3.10 收尾（**02:45 前**）：

```sh
# VM 裡：移除建置金鑰、把 sudo 改成要密碼
sed -i '/<BUILD_PUBKEY 的最後一欄>/d' ~/.ssh/authorized_keys
sudo sed -i 's/NOPASSWD:ALL/ALL/' /etc/sudoers.d/90-cloud-init-users
# 主機上：
sudo shred -u /root/hub-snap/build-key /root/hub-snap/build-key.pub /root/hub-snap/user-data
sudo virsh autostart hub
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/3-after
```
預期：`hub` 標為 autostart；比對 `1-after` 和 `3-after`，只多出 hub 的橋接、網路、規則與 `ip_forward`；`<HEALTHCHECK>` 全部 exit 0。

**步驟 3 的退回**（VM 裡還沒有任何資料）：`sudo virsh destroy hub; sudo virsh undefine hub --remove-all-storage; sudo rm -f /var/lib/libvirt/images/base.img`，再到 Tailscale 後台移除這台機器。

## 如果 VM 連不出去而主機有 Docker

Docker 把 FORWARD 預設設成丟棄時會這樣。**只允許**在 `DOCKER-USER` 加這兩條（Docker 的預設政策和它的鏈不動；`hub_vm_guard` 的丟棄仍然有效）：

```sh
sudo iptables -I DOCKER-USER -i virbr-hub -j ACCEPT
sudo iptables -I DOCKER-USER -o virbr-hub -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
```
退回：同樣兩行把 `-I` 換成 `-D`。這兩條重開機後不會保留，回報給使用者決定怎麼固定下來。
