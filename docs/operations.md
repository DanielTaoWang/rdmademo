# 展場操作手冊

這份手冊說明怎麼在**沒有網路**的展場把 RDMA KV Cache Demo 跑起來、怎麼選 RAM / SSD 模式、怎麼改 IP 等設定，以及系統架構。給維護的人看;展場人員看的精簡版是 [`deploy/offline/README.md`](../deploy/offline/README.md)(離線包裡的 `README.md`),兩邊的步驟改了要一起改。

## 0. 快速開始(每次開展)

展示分兩種模式，三台機器要選同一種:

| 模式 | 遠端 lane(114) | 本機 lane(72) | app 的 `DEMO_MODE` |
| --- | --- | --- | --- |
| **RAM**:快取存在遠端 RAM 對本機 RAM | `ram` | `ram-local` | `ram` |
| **SSD**:快取存在遠端 SSD 對本機 SSD | `ssd` | `ssd-local` | `ssd` |

1. **兩台 LLM server 選模式**(只要換模式時才做;開機服務會記住，之後每次開機都自動起這個模式):

   ```bash
   # 114(遠端 lane)
   cd ~/Workspace/daniel/rdmademo/llm-server && sudo ./install.sh ram     # SSD 模式:ssd
   # 72(本機 lane)
   cd ~/Workspace/daniel/rdmademo/llm-server && sudo ./install.sh ram-local   # SSD 模式:ssd-local
   ```

   cache server(U160)開機就會同時分享 RAM 和 SSD,不用選。三台開機順序不拘。

2. **app 主機選模式並啟動**(在離線包資料夾裡):

   ```bash
   echo DEMO_MODE=ram > .env      # SSD 模式寫 DEMO_MODE=ssd;不寫就是 ram
   docker compose up -d
   ```

   換模式：改 `.env` 再 `docker compose up -d --force-recreate`。

3. 開 <http://localhost:8000>,等文件選單不再顯示「準備中」(約 3 分鐘)就可以提問。

第一次在新的 app 主機上跑，要先載入映像檔、改 IP,見第 4 節。

## 1. 系統架構

展場要講的是:**KV 快取放在 RDMA 遠端，和放在本機一樣快。** 同一個問題同時送給兩台 vLLM,每題都先清掉 GPU(與 LMCache 的中轉 RAM),只能從快取層讀 KV,網頁並排顯示兩邊的首字時間(TTFT)。

```
 展場電腦(瀏覽器)
        │  http://<app 主機 IP>:8000
        ▼
 ┌────────────────────────────────┐
 │ app 主機(Docker:rdma-demo)    │  網頁 + FastAPI 後端
 │ config.ram.yaml / config.ssd.yaml │  ← .env 的 DEMO_MODE 選一份
 └───────────────┬────────────────┘
                 │ 每一題:清 GPU(+ LMCache L1)→ POST /v1/chat/completions
        ┌────────┴────────────────────────┐
        ▼                                 ▼
 ┌──────────────────────────┐     ┌──────────────────────────┐
 │ 114  vLLM + LMCache :8001  │     │ 72  vLLM + LMCache :8001   │
 │ 遠端 lane                  │     │ 本機 lane                  │
 │ ram:L2 = U160 的 RAM       │     │ ram-local:72 的 RAM(L1)  │
 │ ssd:L2 = U160 的 SSD       │     │ ssd-local:72 的 NVMe       │
 └────────────┬─────────────┘     └──────────────────────────┘
              │ RDMA(100GbE RoCE):Mooncake(RAM)/ NVMe-oF(SSD)
              ▼
 ┌──────────────────────────┐
 │ U160  cache server         │
 │ Mooncake 45 GiB RAM        │
 │ NVMe-oF 匯出 nvme0n1p3     │
 └──────────────────────────┘
```

| 元件 | 跑在哪 | 用什麼起 |
| --- | --- | --- |
| Demo app(網頁 + 後端) | app 主機(目前由 114 兼任，放在 `~/Workspace/daniel/rdma-demo-offline`) | 本離線包的 `docker-compose.yml` |
| vLLM + LMCache,遠端 lane | 114(10.204.16.114) | `deploy/lmcache/llm-server`,開機服務 `kvcache-llm` |
| vLLM + LMCache,本機 lane | 72(10.204.16.72) | `deploy/lmcache/llm-server`,開機服務 `kvcache-llm` |
| cache server(RAM + SSD) | U160(RDMA 10.10.10.1) | `deploy/lmcache/cache-server`,開機服務 `kvcache-share` |
| 硬體監控 | 114、72 | 各台的 `client-rust` 服務(port 3899) |

- 瀏覽器只連 app 主機;vLLM 的位址只寫在 app 的設定檔(`config.ram.yaml`、`config.ssd.yaml`)。
- app 啟動後會把每份文件送給兩台 vLLM 各算一次(暖機),讓文件的 KV 先寫進快取層;完成前，文件選單顯示「準備中」。vLLM 還沒起來時暖機會失敗,app 每 10 秒自動重試，**所以 app 和 vLLM 誰先起都可以**。只要有一台暖機成功就能提問，另一台那一欄會顯示「連線不上」,等它起來、重試成功後自動恢復。
- 每一題都是「整份文件 + 這一題」,不帶前面的對話。
- LLM server 的部署、各模式的細節見 `deploy/lmcache/README.md`;流程圖與 vLLM 參數說明見 [architecture.md](architecture.md)。

## 2. 離線包內容

| 檔案 | 用途 |
| --- | --- |
| `rdma-demo-image.tar` | app 的 Docker 映像檔(`rdma-demo:latest`),用 `docker load` 載入 |
| `docker-compose.yml` | 啟動 app,不需要 build |
| `config.ram.yaml`、`config.ssd.yaml` | **展場要改的設定**:vLLM 位址、欄位標題、是否關思考。RAM 模式和 SSD 模式各一份，用 `.env` 的 `DEMO_MODE=ram\|ssd` 選(不寫就是 `ram`) |
| `documents/` | 文件;每份一個資料夾，內有 `document.md`、`meta.yaml` |
| `css/app.css` | 網頁的樣式(未壓縮),可以在展場直接改，見 5.1 |
| `README.md` | 展場使用說明(來源:`deploy/offline/README.md`) |

離線包只放展場用得到的東西。本手冊、架構文件和 LLM server 的部署檔(`deploy/lmcache/`)都在 repo 裡，不放進離線包;114、72 上的 `~/Workspace/daniel/rdmademo/llm-server` 已經裝好。

離線包**不含** vLLM / LMCache 映像檔與模型(`unsloth/Qwen3.8-27B-FP8`),它們太大，已經在 114、72 上。換新伺服器時，要先在有網路的地方準備好，見 `deploy/lmcache/README.md`。

## 3. 出發前：做離線包(在有網路的開發電腦)

```bash
cd rdmademo
bash scripts/build_image.sh
```

產生 `offline/rdma-demo-offline/` 資料夾與 `offline/rdma-demo-offline.tar.gz`,把其中一個複製到隨身碟。

app 主機**事先**要裝好 Docker(Windows 用 Docker Desktop,Linux 用 Docker Engine + compose plugin);展場沒網路就裝不了。

## 4. 展場：第一次啟動

以下 app 主機的指令在 Linux shell 與 Windows PowerShell 都一樣。

### 4.1 先確認兩台 LLM server 起好了

兩台都有開機服務，開機就會依 `install.sh` 選的模式起來(見第 0 節)。確認目前的模式和狀態:

```bash
grep ^MODE ~/Workspace/daniel/rdmademo/llm-server/config.env   # 114 要是 ram 或 ssd,72 要是 ram-local 或 ssd-local
journalctl -u kvcache-llm -b                                    # 啟動時清了什麼、起了哪個模式
```

模型載入要幾分鐘。確認好了:

```bash
curl http://<伺服器 IP>:8001/v1/models      # 回傳含 unsloth/Qwen3.8-27B-FP8 的 JSON 就是好了
```

### 4.2 在 app 主機取得映像檔

**方式 A:docker pull image**(展場連得到公司 registry 時;image 要先在開發電腦推上去,見專案 README「推到 registry」)

```bash
tar -xzf rdma-demo-offline.tar.gz           # 只需要裡面的 compose、config.*.yaml、documents/
cd rdma-demo-offline
echo "DEMO_IMAGE=<registry>/rdma-demo:<版本>" > .env   # compose 會自動讀這個檔
docker login <registry>
docker compose pull
```

**方式 B:從檔案起**(不需網路)

```bash
tar -xzf rdma-demo-offline.tar.gz           # 若帶的是資料夾就跳過
cd rdma-demo-offline
docker load -i rdma-demo-image.tar          # 看到 Loaded image: rdma-demo:latest
```

### 4.3 選模式、改設定檔的 IP

在 compose 檔所在資料夾的 `.env` 寫上要展示的模式(兩台 LLM server 也要起對應的模式，見第 0 節):

```bash
echo DEMO_MODE=ram >> .env     # RAM 模式;SSD 模式寫 DEMO_MODE=ssd。不寫就是 ram
```

用方式 A 時 `.env` 已經有 `DEMO_IMAGE`,用 `>>` 接在後面，不要蓋掉。

兩份設定的差別只有欄位標題，以及本機 lane 要不要清 LMCache 的 L1(`lmcache_url`),都已經寫好，不用改:

| | `config.ram.yaml` | `config.ssd.yaml` |
| --- | --- | --- |
| 欄位標題 | 快取存在遠端 RAM / 本機 RAM | 快取存在遠端 SSD / 本機 SSD |
| 本機 lane 的 `lmcache_url` | 不設(KV 就在 L1,清了就沒了) | `http://<72 的 IP>:8080` |

IP 跟這次不同時，用任何文字編輯器打開**兩份**設定檔，把兩條 lane 的 `base_url`(以及 `lmcache_url`、`hardware.monitor_url`)改成展場的 IP:

```yaml
lanes:
  - id: remote
    base_url: http://<114 的 IP>:8001/v1        # ← 改這裡
    lmcache_url: http://<114 的 IP>:8080
    ...
  - id: local
    base_url: http://<72 的 IP>:8001/v1         # ← 改這裡
    ...
```

- 結尾的 `/v1` 要保留。
- vLLM 如果就跑在 app 主機自己身上,用 `http://host.docker.internal:8001/v1`,不要用 `127.0.0.1`(那會指到容器自己)。
- 先在 app 主機上用 `curl http://<IP>:8001/v1/models` 確認連得到。

### 4.4 啟動 app

```bash
docker compose up -d
docker compose ps                           # STATUS 一陣子後顯示 (healthy)
docker compose logs -f                      # 看暖機進度,Ctrl+C 離開(不會停掉 app)
```

### 4.5 打開網頁

- app 主機自己:<http://localhost:8000>
- 展場其他電腦:`http://<app 主機 IP>:8000`

打不開時,通常是 app 主機的防火牆擋了 8000。Windows 用系統管理員 PowerShell 開放:

```powershell
New-NetFirewallRule -DisplayName "RDMA demo 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow
```

等文件選單不再顯示「準備中」就可以提問。

## 5. 改設定

改完設定檔、`.env` 的 `DEMO_MODE` 或 `documents/` 之後,**重建容器**才會生效:

```bash
docker compose up -d --force-recreate
```

不要只用 `docker compose restart`:有些編輯器存檔時會換掉整個檔案,容器裡看到的仍是舊內容,重建容器才保證讀到新檔。

重建後 app 會重新暖機(文件已在快取層時，幾秒內完成)。

| 想改什麼 | 改哪裡 |
| --- | --- |
| vLLM 的 IP / port | 設定檔的 `lanes[].base_url` |
| 欄位標題 | 設定檔的 `lanes[].title` |
| 思考開或關 | 設定檔的 `extra_body`(改了會改變 prompt,自動重新暖機) |
| 加 / 換文件 | `documents/<id>/document.md` 與 `meta.yaml`(格式見專案 README 的「文件」一節) |
| 硬體監控的位址、SSD、GPU 數字 | 設定檔的 `lanes[].hardware`(監控服務是各台機器上的 client-rust,port 3899) |
| 網頁的 port | `docker-compose.yml` 的 `ports`,例如 `"80:8000"` 改用 80 |

### 5.1 緊急改網頁樣式(CSS)

`css/app.css` 是網頁的全部樣式,沒有壓縮、保留註解,用記事本就能改。這個資料夾掛進容器,**存檔後在瀏覽器按 Ctrl+F5 就生效**,不用重建容器或 image。

- 改之前先備份一份(例如 `copy csspp.css csspp.css.bak`),改壞了換回來即可。
- 顏色、間距集中在檔案開頭的 `:root` 變數(`--accent`、`--space-4` 等),優先改這裡。
- 這份 CSS 要和 image 同一次打包;用方式 A 從 registry 拉了別的版本時,要一起換成那次打包的 `css/`。
- 在展場改過的東西要記得帶回來改進 `frontend/src/` 的原始碼,否則下次打包會蓋掉。

## 6. 日常操作

| 要做什麼 | 指令(在 `rdma-demo-offline/` 裡) |
| --- | --- |
| 看狀態 | `docker compose ps` |
| 看 log | `docker compose logs -f` |
| 停止 | `docker compose down` |
| 啟動 | `docker compose up -d` |

`restart: unless-stopped`:電腦或 Docker 重開後 app 會自己起來;只有用 `docker compose down` 停掉的才不會。

## 7. 每天開展前:清 SSD 快取(建議)

**LMCache 的 SSD 模式會自動清：** 114 的 `ssd` 模式每次啟動都會先清空遠端分割區上的 `~/kv-ssd/lmcache/`,72 的 `ssd-local` 清空 `~/kv-local-ssd/`,再啟動容器。開機服務和 `start-*.sh` 都會跑到這一步，所以每天開機就等於清過一次。RAM 模式不用清:Mooncake 的資料在 U160 重開機時就沒了，本機 RAM 在 72 重開機時就沒了。

清完之後要讓網站重新暖機。網站已經暖好的 lane 不會再自動暖機，所以如果只有 LLM server 重開、app 沒有跟著重開，要在 app 主機執行 `docker compose up -d --force-recreate`,否則第一題會整份重算(約 3 分鐘)。展場每天所有機器一起開機時，不必另外處理。

以下是 `OffloadingConnector`(`deploy/` 的 compose)要手動清的步驟。

vLLM 的 SSD 快取從不刪檔,測試越多佔越多空間。開展前清一次,磁碟上就只剩暖機寫入的文件(產品規格書約 42 GB,兩台各一份):

1. 在兩台伺服器停 vLLM:`docker compose -f <compose 檔> down`
2. 清空快取資料夾(先 `ls` 確認是對的資料夾再刪):
   - 伺服器 A:`sudo rm -rf /mnt/remote-bca/kvoffload/*`
   - 伺服器 B:`sudo rm -rf ./cache-data/*`(在 compose 檔所在資料夾)
3. 起 vLLM:`docker compose -f <compose 檔> up -d`
4. 在 app 主機重新暖機:`docker compose up -d --force-recreate`

vLLM 被強制關掉過的話,`/dev/shm` 可能殘留 `vllm_offload_*.mmap`(SSD 設定每個 24 GiB,RAM 設定 50 GiB)導致下次起不來,見下表。用 `llm-server`(114、72 的開機服務和 `start-*.sh`)啟動時會自動刪掉沒有程序在用的這類檔案。

## 8. 疑難排解

| 狀況 | 原因與處理 |
| --- | --- |
| 某一欄顯示「連線不上」 | app 連不到那台 vLLM(關機、vLLM 沒起來、IP 錯)。另一台照常可以展示;修好後不用重啟 app,10 秒內重試成功就恢復 |
| 文件一直「準備中」或「暖機失敗」 | 兩台都連不到 vLLM。`docker compose logs` 會看到 `warmup failed ... retrying`;檢查設定檔的 IP、在 app 主機 `curl http://<IP>:8001/v1/models`。修好後不用重啟,下一次重試就會成功 |
| 某一欄顯示 `reset_prefix_cache returned HTTP 404` | 那台 vLLM 沒開 `VLLM_SERVER_DEV_MODE=1`;用 `deploy/` 裡的 compose 檔起 |
| 某一欄 `reset_prefix_cache still busy` | 那台 vLLM 還有請求在跑;等一下再問 |
| 首字時間突然變很慢(5 秒以上) | 快取沒命中、整段重算。確認 vLLM 沒開 MTP(`--speculative-config`),以及伺服器 A 的 `/mnt/remote-bca` 有掛載 |
| LMCache 那台每題 TTFT 幾十秒以上，暖機時 vLLM log 一直出現 `<preempted>` | vLLM 沒加 `--no-async-scheduling`,長文件被一直 preempt,快取只存進一部分。加上參數後重啟 vLLM,並清空 L2(Mooncake 重啟)後重新暖機 |
| LMCache 那台起不來,Mooncake log 有 handshake / RTR 失敗 | RoCE GID index 對不上(cache server 多了 IPv6 link-local 位址)。compose 用 `gid-entry.sh` 自動偵測;仍失敗就在 cache server 執行 `nmcli con mod "<連線名稱>" ipv6.method ignore` 後重開網路 |
| vLLM 起不來,log 寫 `/dev/shm` 空間不足 | 舊的 `vllm_offload_*.mmap` 殘留。確認沒有程序使用(`sudo fuser /dev/shm/vllm_offload_*`)後刪除。`llm-server` 啟動時會自動做這一步 |
| 伺服器 A 的 vLLM 起不來,說 `/mnt/remote-bca/kvoffload` 不存在 | 遠端碟沒掛載(compose 刻意不自動建資料夾,避免寫到本機碟)。照 nvme-of-rdma.md 連線、掛載 |
| 容器一直重啟,log 寫 `PermissionError: ... /app/config.yaml` | app 在容器裡以一般使用者(uid 10001)執行,讀不到權限太嚴的檔案。Linux 上執行 `chmod 644 config.*.yaml`、`chmod -R a+rX documents` |
| 硬體監控那一欄顯示「監控連不上」 | 那台機器的 client-rust 沒在跑,或 app 主機連不到它的 3899。在 app 主機 `curl http://<IP>:3899/api/mem/dynamic` 確認 |
| 硬體監控沒有 SSD 那一格 | `ssd_mount` 寫的掛載點不在那台機器上(例如遠端碟沒掛載)。在那台機器 `findmnt <掛載點>` 確認 |
| 其他電腦打不開網頁 | app 主機防火牆擋了 8000(見 4.5),或兩台不在同一網段 |
| `docker load` 後 `docker compose up` 還想 build 或下載 | 不是在 `rdma-demo-offline/` 資料夾裡執行,用到了別的 compose 檔 |
