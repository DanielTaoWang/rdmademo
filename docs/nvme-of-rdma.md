# 用 NVMe-oF(RDMA)把遠端 SSD 掛成本機碟

讓跑 vLLM 的電腦(**本機**)透過 RDMA 使用另一台電腦(**對端**)上的 NVMe SSD,當成 KV cache 的遠端儲存層。掛好之後,對 vLLM 來說它就是一個普通資料夾,compose 只要把 `/kvoffload` 指過去。

```
 本機(跑 vLLM)                              對端(放 SSD)
 nvme-rdma(initiator)  ── RDMA 網路 ──>  nvmet-rdma(target)
 /dev/nvme1n1 → /mnt/remote-bca             /dev/ubuntu-vg/ubuntu-lv(實體 SSD)
```

## 最重要的一條規則

**同一顆碟同一時間只能有一邊掛載。** ext4 不是共享檔案系統,本機和對端同時掛載寫入會毀損資料。分享出去的期間,對端絕對不能掛載那顆碟;本機要掛之前,一定先在對端確認沒有掛著(第 2 步)。

## 本次的實際值(換電腦時替換)

| 項目 | 這次的值 | 怎麼查 |
| --- | --- | --- |
| 對端 RDMA IP | `10.10.10.11` | 對端 `ip -br addr`,找 RDMA 網卡(如 `ens8191np0`)的 IP |
| 要分享的碟 | `/dev/ubuntu-vg/ubuntu-lv`(實體碟序號 `BCA12212130070001`) | 對端 `lsblk -o NAME,SIZE,SERIAL,MODEL,MOUNTPOINTS` |
| **不可動的碟** | 對端系統碟 `YCA12609170010006` | 對端 `findmnt /` 看系統碟是哪顆 |
| subsystem NQN | `nqn.2026-10.com.innodisk:kv-bca` | 自己取名,格式 `nqn.年-月.反向網域:名稱` |
| 本機 host NQN | `nqn.2014-08.org.nvmexpress:uuid:88ba5aef-9760-421d-a27b-b5ccb2590536` | 本機 `cat /etc/nvme/hostnqn` |
| 連接埠 | `4420` | NVMe-oF 的慣用埠 |
| 本機掛載點 | `/mnt/remote-bca` | 自己決定 |

---

## 1. 兩邊都要先確認:RDMA 網路是通的

```bash
rdma link show
```
列出 RDMA 裝置。要看到 `state ACTIVE physical_state LINK_UP`;名稱開頭是 `roce` 代表跑在乙太網路上的 RDMA(RoCE)。

```bash
ip -br addr
```
列出每張網卡的 IP。RoCE 要靠 RDMA 網卡上的 IP 互連,兩邊都要有,而且在同一個網段(例如 `10.10.10.x`)。

```bash
ping -c 3 <對方的 RDMA IP>
```
確認兩邊的 RDMA 網卡之間 IP 通。不通的話後面全部不會成功。

---

## 2. 對端:確認要分享的碟,而且沒有掛載

```bash
lsblk -o NAME,SIZE,SERIAL,MODEL,FSTYPE,MOUNTPOINTS
```
列出所有碟和序號。用序號對照,確認要分享的是測試碟,不是系統碟。

```bash
findmnt /
```
看系統碟是哪一顆。要分享的碟**不能**是這裡顯示的那顆。

```bash
lsblk -dno SERIAL /dev/disk/by-id/nvme-M.2__P80__4TG2-P_BCA12212130070001
```
用 by-id 名稱再確認一次序號,必須印出 `BCA12212130070001`。by-id 名稱綁定硬體,不會因為開機順序改變而指到別顆碟。

### 先判斷這顆碟是哪一種

```bash
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS /dev/disk/by-id/nvme-M.2__P80__4TG2-P_BCA12212130070001
```
看這顆碟底下的結構,依結果選一種做法:

| `lsblk` 看到的 | 這顆碟是 | 要分享的 `device_path` |
| --- | --- | --- |
| 底下有 `TYPE` 是 `lvm` 的項目(`FSTYPE` 有 `LVM2_member`) | 有 LVM | `/dev/<VG 名稱>/<LV 名稱>`,見下方「有 LVM」 |
| 底下有 `part`,其中一個是 ext4 | 一般分割區 | 那個分割區,見下方「沒有 LVM:分享分割區」 |
| 底下什麼都沒有,`FSTYPE` 也是空的 | 空白碟 | 整顆碟,見下方「沒有 LVM:分享整顆空白碟」 |

### 有 LVM

```bash
sudo vgchange -ay ubuntu-vg
```
這顆測試碟上原本有一個 LVM(裡面有既有資料)。這行啟用它,產生 `/dev/ubuntu-vg/ubuntu-lv`。我們分享的是這個 LV,不重新格式化,原本的資料不會被刪。VG 名稱用 `sudo vgs` 查,LV 名稱用 `sudo lvs` 查。

```bash
DEV=/dev/ubuntu-vg/ubuntu-lv
```
把要分享的裝置記成變數,後面第 3 步會用到。

### 沒有 LVM:分享分割區

碟上有一般分割區,而且裡面是要保留的檔案系統時,只分享那個分割區。

```bash
ls -l /dev/disk/by-id/ | grep BCA12212130070001
```
列出這顆碟和它的分割區的 by-id 名稱。分割區名稱結尾是 `-part1`、`-part2`。

```bash
DEV=/dev/disk/by-id/nvme-M.2__P80__4TG2-P_BCA12212130070001-part1
```
選要分享的那個分割區(`lsblk` 裡 `FSTYPE` 是 ext4 的那個)。一樣用 by-id,不要用 `/dev/nvme1n1p1`,開機順序一變,這種名稱可能指到別顆碟。

### 沒有 LVM:分享整顆空白碟

碟上沒有任何資料時,直接分享整顆,檔案系統之後在本機建立(第 5 步)。

```bash
DEV=/dev/disk/by-id/nvme-M.2__P80__4TG2-P_BCA12212130070001
```
by-id 名稱不加 `-part`,代表整顆碟。

```bash
sudo wipefs -n $DEV
```
`-n` 代表只列出、不清除。要確認這顆碟上真的沒有任何分割表或檔案系統簽章。有列出東西的話,代表碟上可能有資料,先停下來確認,不要當成空白碟處理。

### 不管是哪一種,都要確認沒有掛載

```bash
lsblk -o NAME,MOUNTPOINTS $DEV
```
`MOUNTPOINTS` 必須全部是空的,包括底下的分割區。

```bash
findmnt -S $DEV
```
再確認一次。**必須沒有輸出。** 有輸出(例如掛在 `/mnt/bca`)就要先卸載:

```bash
sudo fuser -vm /mnt/bca
```
看有沒有程式正在用這個掛載點。只有一行 `kernel mount` 代表沒人在用;有列出程式就先查清楚,不要硬拆。

```bash
sudo umount /mnt/bca
```
卸載。之後再跑一次 `findmnt -S $DEV`,沒有輸出才算完成。

```bash
sudo blkid $DEV
```
印出這個裝置的 UUID。`/etc/fstab` 常用 UUID 而不是裝置名稱來寫,下一步要用它來找。空白碟沒有 UUID,這一步和下一步可以跳過。

```bash
grep -n "<上一步的 UUID>\|ubuntu--vg-ubuntu--lv\|ubuntu-vg/ubuntu-lv\|BCA12212130070001" /etc/fstab
```
確認開機時不會自動掛載,UUID、LV 名稱、by-id 名稱三種寫法都要找。有輸出的話,在那一行前面加 `#`,否則對端一重開機就會自己掛上,變成兩邊同時寫入。

---

## 3. 對端:把碟透過 RDMA 分享出去

```bash
sudo modprobe nvmet-rdma
```
載入「透過 RDMA 提供 NVMe」的核心模組(target 端)。它會順帶載入 `nvmet`,並出現設定目錄 `/sys/kernel/config/nvmet`。

```bash
CFG=/sys/kernel/config/nvmet
NQN=nqn.2026-10.com.innodisk:kv-bca
HOST=nqn.2014-08.org.nvmexpress:uuid:88ba5aef-9760-421d-a27b-b5ccb2590536
```
設定三個變數,後面的指令共用。`NQN` 是這份分享的名字;`HOST` 是本機的身分(本機 `cat /etc/nvme/hostnqn` 查到的值)。

```bash
sudo mkdir $CFG/subsystems/$NQN
```
建立一個 subsystem,也就是「一份分享」。nvmet 的設定全部用在 `/sys/kernel/config` 底下建資料夾、寫檔案的方式完成。

```bash
echo 0 | sudo tee $CFG/subsystems/$NQN/attr_allow_any_host
```
關閉「任何人都能連」。之後只有列在白名單的主機能連,避免別台電腦誤連、同時寫入。

```bash
sudo mkdir $CFG/hosts/$HOST
```
登記本機的身分。

```bash
sudo ln -s $CFG/hosts/$HOST $CFG/subsystems/$NQN/allowed_hosts/$HOST
```
把本機加進這份分享的白名單。

```bash
sudo mkdir $CFG/subsystems/$NQN/namespaces/1
```
在分享裡建立第 1 個 namespace,也就是本機會看到的那一顆碟。

```bash
echo -n $DEV | sudo tee $CFG/subsystems/$NQN/namespaces/1/device_path
```
指定這個 namespace 背後是哪個實體裝置,也就是第 2 步選的 `$DEV`:LV、分割區或整顆碟。如果開了新的終端機,`$DEV` 會不見,要重新設定一次。

```bash
echo 1 | sudo tee $CFG/subsystems/$NQN/namespaces/1/enable
```
啟用這個 namespace。啟用後就不能再改 `device_path`,要改得先寫 `0` 停用。

```bash
sudo mkdir $CFG/ports/1
echo 10.10.10.11 | sudo tee $CFG/ports/1/addr_traddr
echo rdma        | sudo tee $CFG/ports/1/addr_trtype
echo 4420        | sudo tee $CFG/ports/1/addr_trsvcid
echo ipv4        | sudo tee $CFG/ports/1/addr_adrfam
```
建立一個連接埠:聽在對端 RDMA 網卡的 IP、傳輸方式 RDMA、埠號 4420、IPv4。IP 一定要是 RDMA 網卡的 IP,不是一般管理網路的 IP。

```bash
sudo ln -s $CFG/subsystems/$NQN $CFG/ports/1/subsystems/$NQN
```
把這份分享掛到連接埠上。這一步做完,本機才連得到。

### 確認分享狀態

```bash
ls $CFG/ports/1/subsystems/
```
要看到 `nqn.2026-10.com.innodisk:kv-bca`,代表這個埠正在分享它。

```bash
ls $CFG/subsystems/$NQN/allowed_hosts/
```
要看到本機的 host NQN。

```bash
cat $CFG/subsystems/$NQN/namespaces/1/device_path $CFG/subsystems/$NQN/namespaces/1/enable
```
要印出第 2 步選的裝置(例如 `/dev/ubuntu-vg/ubuntu-lv`)和 `1`。

```bash
sudo dmesg | grep -i nvmet | tail
```
本機連上之後,這裡會出現 `creating ... controller ... for NQN <本機的 host NQN>`。

---

## 4. 本機:連上遠端碟

```bash
cat /etc/nvme/hostnqn
```
本機的身分。必須和對端白名單裡的 `HOST` 完全一樣,否則會被拒絕。沒有這個檔案的話,先裝 `nvme-cli`(`sudo apt install nvme-cli`),它會自動產生。

```bash
sudo modprobe nvme-rdma
```
載入「透過 RDMA 使用遠端 NVMe」的核心模組(initiator 端)。

```bash
sudo nvme discover -t rdma -a 10.10.10.11 -s 4420
```
問對端「你分享了哪些碟」。只是查看,不會連線。要看到 `subnqn: nqn.2026-10.com.innodisk:kv-bca`。

```bash
sudo nvme connect -t rdma -a 10.10.10.11 -s 4420 -n nqn.2026-10.com.innodisk:kv-bca
```
真正連線。成功後,本機會多出一顆 NVMe 碟(例如 `nvme1n1`),像插在本機一樣。

```bash
sudo nvme list-subsys
```
確認連線狀態。要看到 `kv-bca` 底下有 `rdma traddr=10.10.10.11,trsvcid=4420 live`。

```bash
lsblk -o NAME,SIZE,TRAN,FSTYPE,SERIAL,MOUNTPOINTS
```
找出遠端碟的名稱:`TRAN` 欄是 `rdma` 的那一顆。注意不要和本機自己的碟(`TRAN` 是 `nvme`)搞混。

```bash
ls -l /dev/disk/by-id/ | grep Linux
```
遠端碟的 by-id 名稱是 `nvme-Linux_<序號>`。**序號每次重新分享都可能變**,所以每次都要重新查,不要照抄上次的。

---

## 5. 本機:檢查並掛載

```bash
lsblk -o NAME,SIZE,TRAN,FSTYPE /dev/nvme1n1
```
看遠端碟上有沒有檔案系統。不管對端分享的是 LV、分割區還是整顆碟,本機看到的都是一整顆碟(`nvme1n1`),沒有分割區:

- `FSTYPE` 是 `ext4`:對端分享的是 LV 或分割區,裡面原本就有檔案系統,接著做 `fsck`。
- `FSTYPE` 是空的:對端分享的是空白碟,要先建立檔案系統(下一段)。

### 只有空白碟要做:建立檔案系統

```bash
sudo wipefs -n /dev/nvme1n1
```
`-n` 只列出、不清除。再確認一次碟上沒有任何簽章。有列出東西就停下來,代表碟上其實有資料。

```bash
sudo mkfs.ext4 -L kvremote /dev/nvme1n1
```
在遠端碟上建立 ext4 檔案系統,標籤叫 `kvremote`。**這會清掉整顆碟**,只能對確認過是空白的碟執行,而且只做一次,以後重新連線不用再做。`/dev/nvme1n1` 一定要是 `lsblk` 裡 `TRAN` 為 `rdma` 的那顆,打錯成本機的碟會把本機資料清掉。

### 檢查

```bash
sudo fsck.ext4 -n /dev/nvme1n1
```
掛載前做一次唯讀檢查。`-n` 代表只檢查、不修改。如果以前曾經兩邊同時掛過,這裡會看到錯誤;有錯誤就先停下來,不要掛載。

```bash
sudo mkdir -p /mnt/remote-bca
```
建立掛載點。

```bash
sudo mount /dev/disk/by-id/nvme-Linux_<序號> /mnt/remote-bca
```
掛載。用 by-id 名稱,不會因為重新連線後改名(`nvme1n1` 變 `nvme2n1`)而掛錯碟。

```bash
sudo mkdir -p /mnt/remote-bca/kvoffload
```
vLLM 只用這個子資料夾。碟上可能有原本的資料,清快取時只清這個資料夾。

```bash
df -h /mnt/remote-bca
```
確認掛載成功,並看剩餘空間。KV cache 一題約寫 0.2 GB、一份新文件約 3 GB(產品規格書約 42 GB),而且不會自動清除。

### 讓 vLLM 使用

compose 裡把本機 SSD 的掛載換成遠端碟,其他設定和本機 SSD 版完全一樣:

```yaml
    volumes:
      - /mnt/remote-bca/kvoffload:/kvoffload
```

---

## 6. 用完要拆掉時

先拆本機,再拆對端,順序反過來會讓本機的碟突然消失。

### 本機

```bash
sudo docker compose -f <compose 檔> down
```
先停 vLLM,確保沒有程式在寫遠端碟。

```bash
sudo umount /mnt/remote-bca
```
卸載。

```bash
sudo nvme disconnect -n nqn.2026-10.com.innodisk:kv-bca
```
中斷連線。之後 `lsblk` 就看不到那顆 `rdma` 碟。

### 對端

```bash
sudo rm $CFG/ports/1/subsystems/$NQN
```
從連接埠上拿掉這份分享,本機就再也連不到。

```bash
echo 0 | sudo tee $CFG/subsystems/$NQN/namespaces/1/enable
sudo rmdir $CFG/subsystems/$NQN/namespaces/1
sudo rm $CFG/subsystems/$NQN/allowed_hosts/$HOST
sudo rmdir $CFG/subsystems/$NQN
sudo rmdir $CFG/hosts/$HOST
sudo rmdir $CFG/ports/1
```
依序停用並刪除 namespace、白名單、subsystem、host、port。configfs 只能由內往外刪,順序錯了會出現 `Directory not empty`。

拆完之後,對端才可以再自己掛載那顆碟(例如 `sudo mount /dev/ubuntu-vg/ubuntu-lv /mnt/bca`)。如果分享的是整顆空白碟,而且已經在本機格式化過,對端看到的會是一整顆沒有分割表的 ext4,要直接掛整顆碟,不是掛分割區。

---

## 重開機之後

這些設定**都不會保留**:

- 對端:`/sys/kernel/config/nvmet` 是記憶體裡的設定,重開機後消失,要重跑第 3 步。也可以裝 `nvmetcli`,用 `sudo nvmetcli save` 存成檔案,開機時 `sudo nvmetcli restore` 還原。
- 本機:連線也會消失,要重跑第 4、5 步(`nvme connect` 和 `mount`)。

不要把遠端碟寫進本機的 `/etc/fstab`。對端還沒準備好時,本機開機會卡在等那顆碟。

---

## 常見訊息

| 訊息 | 意思 |
| --- | --- |
| `mkdir: ... File exists` | 這一項之前就設定過了,不用再建 |
| `ln: ... Permission denied`,路徑裡同一個名稱重複兩次 | 這個連結已經存在,`ln` 試著在連結「裡面」再建一個。等於已經設定好 |
| `special device ... does not exist` | by-id 名稱不對。序號重新分享後會變,用 `ls -l /dev/disk/by-id/ \| grep Linux` 重查 |
| `nvme connect` 失敗,`dmesg` 有 `not allowed` | 本機的 `/etc/nvme/hostnqn` 和對端白名單對不上 |
| `nvme discover` 沒回應 | RDMA IP 不通,或對端沒有建立 port(第 3 步最後兩段) |
| 寫 `device_path` 出現 `Device or resource busy` | namespace 啟用中,要先 `echo 0 > enable` 才能改 |
