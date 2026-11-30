# LMCache 部署:cache server 分享 SSD 與 RAM,LLM server 用設定檔決定用哪個

**狀態(2026-11-30):** 遠端 SSD、遠端 RAM、本機 RAM 都實測過，本機 SSD 還沒跑過。實測數字與遇到的問題見 [`.scratch/endpoint-config/issues/01-endpoint-cache-parameters.md`](../../.scratch/endpoint-config/issues/01-endpoint-cache-parameters.md)。

這個資料夾是部署檔的正本。主機上的副本放在 `~/Workspace/daniel/rdmademo/`(cache server 放在 `~/workspace/daniel/kvcachedemo`),改完要複製過去。

| 角色 | 主機 | RDMA |
|---|---|---|
| LLM server(remote lane) | 114,`apex-x100-a01-ABPI-130`(帳號 `apex-x100-a01`) | 10.10.10.2,`irdma1` |
| cache server | U160,`apex-p300-ASBC-U160`(帳號 `apex-p300`) | 10.10.10.1,`irdma0` |
| LLM server(local lane) | 72,`APEX-X100-A01`(帳號 `innodisk`) | 不用 |

cache server 開機自動同時分享兩種;LLM server 用不同的 compose 決定接哪一種(同時只跑一個，容器名稱相同)。

| 模式 | KV 放哪 | cache server 端 | LLM server 端 | 網站這條 lane |
|---|---|---|---|---|
| `ssd` | U160 的分割區 `nvme0n1p3`(NVMe-oF over RDMA) | `nvmeof-export.sh` | 連線並掛到 `~/kv-ssd`,`compose-ssd.yaml`(L2 `fs_native` + O_DIRECT) | 設 `lmcache_url` |
| `ram` | U160 的 RAM(Mooncake,45 GiB hugepages,QP 3) | `compose.yaml` | `compose-ram.yaml`(L2 `mooncake_store`) | 設 `lmcache_url` |
| `ssd-local` | 本機 NVMe 的 `LOCAL_SSD_DIR` | 不用 | `compose-ssd-local.yaml`(L2 `fs_native`) | 設 `lmcache_url` |
| `ram-local` | 本機 RAM(LMCache L1,沒有 L2) | 不用 | `compose-ram-local.yaml` | **不設** `lmcache_url`,清了就沒了 |

## 檔案

```
deploy/lmcache/
├── build-images.sh            建遠端模式的映像;--push 傳 mooncake-irdma 到 cache server
├── images/
│   ├── mooncake-irdma/        Mooncake v0.3.13.post1 + irdma patch(官方版在 irdma 上連不上)
│   ├── lmcache-mooncake/      遠端模式:vLLM v0.28.0 + 上面的 Mooncake + LMCache 0.5.4 擴充與 patch
│   └── lmcache-local/         本機模式:官方 vLLM v0.28.0(內建 LMCache 0.5.4)+ GPU 暫存區 patch,不需要網路
├── cache-server/              整個目錄複製到 cache server 的 ~/workspace/daniel/kvcachedemo
│   ├── config.env             IP、裝置、RAM 大小、hugepages、NQN
│   ├── compose.yaml           mooncake-master、mooncake-store
│   ├── nvmeof-export.sh       NVMe-oF 匯出 start/stop/status(會拒絕匯出已掛載或在 fstab 的裝置)
│   ├── kvcache-share.service  開機:等 RDMA IP → 確認 hugepages → 匯出 SSD → 起 Mooncake
│   └── install.sh             一次性安裝(sudo):sysctl hugepages、modules-load、systemd
├── llm-server/                整個目錄複製到 LLM server 的 ~/Workspace/daniel/rdmademo/llm-server
│   ├── config.env             114 用:模型、GPU、KV 大小、L1、cache server 位址
│   ├── config.72.env          72 用(只有本機模式的參數):複製成 72 的 config.env
│   ├── compose-{ssd,ram}.yaml             遠端模式
│   ├── compose-{ssd,ram}-local.yaml       本機模式
│   ├── start-{ssd,ram,ssd-local,ram-local}.sh   一鍵起對應模式
│   ├── stop.sh                停所有模式的容器、卸載、斷線
│   ├── _start.sh              上面幾個與開機服務共用的本體
│   ├── kvcache-llm.service    開機:依 config.env 的 MODE 執行 _start.sh boot
│   └── install.sh             一次性安裝(sudo):sudo ./install.sh <模式> 選開機模式
└── tests/                     irdma 登記上限、Mooncake put/get 的測試與 log
```

## 安裝(一次)

```bash
# 114:建遠端模式的映像,並傳 mooncake-irdma 給 cache server
./build-images.sh --push
scp -r cache-server/. apex-p300@10.10.10.1:~/workspace/daniel/kvcachedemo/

# cache server:先用 GParted Live 切出 nvme0n1p3(不格式化、不掛載),再:
cd ~/workspace/daniel/kvcachedemo && sudo ./install.sh

# 72:只要本機模式的映像(從官方 vLLM 映像建，幾秒鐘)
docker pull vllm/vllm-openai:v0.28.0
docker build -t lmcache-local:v0.28.0 images/lmcache-local
cp llm-server/config.72.env llm-server/config.env

# LLM server:選開機要起哪一種,之後開機自動起
cd llm-server && sudo ./install.sh ram     # ssd | ram | ssd-local | ram-local;要換就用另一個參數再跑一次
```

之後 cache server 每次開機都會自動分享。分割區還沒切好時,SSD 分享會略過,RAM 照常分享。
LLM server 開機時依 `config.env` 的 `MODE` 啟動;遠端模式的對面還沒開機就每 5 秒重試、不設上限，所以開機順序不拘。

## 使用(LLM server)

```bash
cd llm-server
./start-ssd.sh            # 遠端 SSD(遠端分割區要先手動格式化過，腳本不會格式化)
./start-ram.sh            # 遠端 RAM
./start-ssd-local.sh      # 本機 SSD
./start-ram-local.sh      # 本機 RAM
./stop.sh                 # 停容器、卸載、斷線
```

- 需要 root,不是的話會自動 sudo(問一次密碼)。
- 每次啟動都會:
  1. 停掉 `~/Workspace/daniel` 底下其他 compose 起的、有用 GPU 的容器(`docker stop`,不刪),讓出 GPU。別人的容器、不用 GPU 的(例如 114 上的網站 app `~/Workspace/daniel/rdma-demo-offline`)都不動;
  2. 刪掉 `/dev/shm` 裡沒有程序在用的 `vllm_offload_*.mmap`(舊的 OffloadingConnector vLLM 被強制停掉時留下的，每個數十 GB);
  3. SSD 類模式清空 L2(`~/kv-ssd/lmcache/` 或 `LOCAL_SSD_DIR`),網站重新暖機後才有快取;
  4. 起對應模式，等 vLLM 就緒(最多 15 分鐘)。
- 只影響這次;開機起哪一種由 `sudo ./install.sh <模式>` 決定(`config.env` 的 `MODE`),start-*.sh 不會改。
- 容器設 `restart: unless-stopped`。遠端 SSD 模式的 lmcache 啟動前檢查 `/l2/.remote-kv-ssd`(只寫在遠端分割區上),沒掛上就不啟動、5 秒後重試，不會寫進本機碟;遠端 RAM 模式先等 Mooncake master。
- NVMe-oF 以 `--ctrl-loss-tmo=-1` 連線:cache server 中途重開機時一直重連，不會移除裝置。
- 只重開 LLM server 時，網站已經暖好的 lane 不會自己重新暖機：在 app 主機 `docker compose up -d --force-recreate`。

## 檢查

```bash
# cache server
systemctl status kvcache-share; sudo ./nvmeof-export.sh status
docker logs mooncake-store 2>&1 | grep -E 'Mounting segment|Failed'
grep -E 'HugePages_(Total|Free)' /proc/meminfo
# LLM server
journalctl -u kvcache-llm -b          # 啟動時清了什麼、起了哪個模式
curl -s localhost:8080/status | python3 -m json.tool | head
```

## 注意

- RDMA 的 GID 格號不寫死：兩邊的 Mooncake 容器由 `gid-entry.sh` 啟動時依 IPv4 自動找。網卡多了 IPv6 位址會把 IPv4 擠到後面的格子(U160 曾因此全部連不上，見 `tests/mooncake-putget`)。
- 遠端 RAM:LLM server 的 L1 用 2 MB hugepages(`install.sh ram` 預留 L1_GB + 0.5 GiB):irdma 以 4 KB 頁登記超過 12 GB 會失敗,2 MB 頁 32 GB 成功(`tests/reg-limit`)。
- 遠端 RAM:114 的 L1 目前 22 GiB。2026-11-30 起，用 hugepages 時 `cudaHostRegister` 在 24 GiB 以上回 `invalid argument`(23 GiB 可以，原因未查)。一題最多放約 16.3 GiB。
- 遠端 RAM:cache server 62 GB,hugepages 預留 46 GiB 後系統約剩 16 GB。開機時 hugepages 配不滿,Mooncake 會起不來(看 `systemctl status kvcache-share` 的 hugepages 行)。
- 本機 RAM:L1 48 GiB(`L1_LOCAL_GB`),產品規格書存進去約 40 GB。滿了不淘汰(`--eviction-policy noop`),已存的文件不會被擠掉。
- vLLM 一定要加 `--no-async-scheduling`(vLLM 0.28 在 `align` 模式會漏 GPU KV),L2 放 SSD 用 `fs_native` 不用 `fs`。原因見 endpoint-config 記錄。
- NVMe-oF 匯出期間,cache server **不可**掛載該分割區。
- `NVME_HOST_NQN` 是自訂值，兩邊 `config.env` 要相同;LLM server 連線時以 `--hostnqn` 帶入。
- docker 可以是 snap 版(114)或 apt 版加 nvidia-container-toolkit(72);開機服務兩種都等。snap 版 docker 只能掛家目錄底下的路徑，所以模型、L2 目錄都放家目錄。
- **一台不要同時裝兩套 docker。** 114 曾多裝 apt 版，搶走 `/var/run/docker.sock`,`docker` 指令連到空的那套。
