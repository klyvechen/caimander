# Tailscale 後台：hub VM 的 tag 與存取規則（使用者本人操作）

建 VM 之前做完。目的（`docs/plans/hub-vm-tunnel.zh-TW.md` 第 4 節）：只有你的裝置能連 VM，而且只到 22 與 443 埠；VM **不能主動連任何** tailnet 裝置。
`<OWNER>` 是你的 Tailscale 登入帳號。填好的內容只留在後台，不要放進 repo。

1. 打開 Tailscale 後台的 **Access controls** 頁面。
2. **先把整份規則複製起來，存到自己的電腦。** 出問題時整份貼回去就是退回。
3. 看一下 **Machines** 頁面：除了自己名下的裝置，有沒有已經掛 tag 的機器、subnet router、exit node。記下來，第 5 步要用。
4. 在 `tagOwners` 加兩個 tag（沒有這個區塊就新增）：

```json
"tagOwners": {
  "tag:hub-vm": ["autogroup:admin"],
  "tag:hub-restore": ["autogroup:admin"],
},
```

5. **拿掉「全部都能連全部」那條規則**（`"src": ["*"]` 配 `"dst": ["*"]` 或 `["*:*"]`）。它留著的話，VM 能連你所有裝置，下面的限制等於沒有。換成（新版後台用 `grants`）：

```json
"grants": [
  // 你自己的裝置之間照舊
  {"src": ["autogroup:member"], "dst": ["autogroup:self"], "ip": ["*"]},
  // 只有你能連 VM，只到 SSH 與管理介面
  {"src": ["<OWNER>"], "dst": ["tag:hub-vm"], "ip": ["tcp:22", "tcp:443"]},
  // 還原機（有了再加）只能到 SSH
  {"src": ["tag:hub-restore"], "dst": ["tag:hub-vm"], "ip": ["tcp:22"]},
],
```

   - 第 3 步記下的東西要各加一條，否則會連不到：其他 tag 的機器（`dst` 寫那個 tag）、subnet router 後面的網段（`dst` 寫那個 CIDR）、exit node（`dst` 寫 `autogroup:internet`）。
   - 你的 tailnet 裡有分享給別人或其他成員的裝置，先停下來問 pm。
   - **任何一條的 `src` 都不能包含 `tag:hub-vm`**（`*` 也算包含）。
   - 檔案用的是舊版 `acls` 的話，同樣意思的寫法是 `{"action": "accept", "src": [...], "dst": ["autogroup:self:*"]}`、`"dst": ["tag:hub-vm:22,443"]`。

6. 如果有 `"ssh"` 區塊，確認裡面沒有任何一條的目的地會包含 `tag:hub-vm`（VM 不開 Tailscale SSH）。
7. 加上測試，讓後台以後幫你把關（`<OTHER_ADDR>` 是你任一台現有裝置的 tailnet 位址）：

```json
"tests": [
  {"src": "<OWNER>", "accept": ["tag:hub-vm:22", "tag:hub-vm:443"]},
  {"src": "tag:hub-vm", "deny": ["<OTHER_ADDR>:22", "<OTHER_ADDR>:443"]},
],
```

8. 按 **Save**。預期：存檔成功。測試不過時不會存檔，照錯誤訊息改，不要把測試刪掉。
9. 確認平常在用的 tailnet 連線都還通（手機、電腦互連、你有在用的服務）。有東西不通：回第 2 步貼回原本的整份，告訴 pm 是哪一個。
10. VM 建好、它執行 `tailscale up` 時印出的網址由你打開核准。之後在 **Machines** 頁面確認這台有 `tag:hub-vm`、沒有開 SSH。

不需要產生 auth key。
