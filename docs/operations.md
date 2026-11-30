# 展場操作手冊

這份手冊說明怎麼在**沒有網路**的展場把 RDMA KV Cache Demo 跑起來、怎麼改 IP 等設定,以及系統架構。

## 1. 系統架構

展場要講的是:**KV 快取放在 RDMA 遠端 SSD,和放在本機 SSD 一樣快。** 同一個問題同時送給兩台 vLLM,兩台都清掉 GPU / CPU 快取、只能從 SSD 讀 KV,網頁並排顯示兩邊的首字時間(TTFT)。

```
 展場電腦(瀏覽器)
        │  http://<app 主機 IP>:8000
        ▼
 ┌──────────────────────────────┐
 │ app 主機(Docker:rdma-demo) │  網頁 + FastAPI 後端
 │   config.yaml   documents/    │  ← 兩個都可以直接改
 └──────────────┬───────────────┘
                │ 每一題:POST /reset_prefix_cache → POST /v1/chat/completions
       ┌────────┴──────────────────────┐
       ▼                               ▼
 ┌───────────────────────┐     ┌───────────────────────┐
 │ vLLM 伺服器 A  :8001    │     │ vLLM 伺服器 B  :8001    │
 │ 快取存在 RDMA 遠端 SSD  │     │ 快取存在本機 SSD        │
 │ GPU → CPU RAM → SSD    │     │ GPU → CPU RAM → SSD    │
 │ /mnt/remote-bca        │     │ ./cache-data(本機碟) │
 └──────────┬────────────┘     └───────────────────────┘
            │ NVMe-oF over RDMA(RoCE)
            ▼
 ┌───────────────────────┐
 │ NVMe-oF target :4420   │
 │ 匯出的 SSD              │
 └───────────────────────┘
```

| 元件 | 跑在哪 | 用什麼起 |
| --- | --- | --- |
| Demo app(網頁 + 後端) | app 主機 | 本離線包的 `docker-compose.yml` |
| vLLM,遠端 SSD | 伺服器 A(目前 10.204.16.84) | `deploy/compose-remote-ssd.yml` |
| vLLM,本機 SSD | 伺服器 B(目前 10.204.16.114) | `deploy/compose-local-ssd.yml` |
| NVMe-oF target | 存放 SSD 的機器(目前 10.10.10.11) | configfs 匯出,見 `docs/nvme-of-rdma.md` |

- 瀏覽器只連 app 主機;vLLM 的位址只寫在 app 的 `config.yaml`。
- app 啟動後會把每份文件送給兩台 vLLM 各算一次(暖機),讓文件的 KV 先寫進 SSD;完成前,文件選單顯示「準備中」。vLLM 還沒起來時暖機會失敗,app 每 10 秒自動重試,**所以 app 和 vLLM 誰先起都可以**。只要有一台暖機成功就能提問,另一台那一欄會顯示「連線不上」,等它起來、重試成功後自動恢復。
- 每一題都是「整份文件 + 這一題」,不帶前面的對話。
- 詳細的流程圖與 vLLM 參數說明見 [architecture.md](architecture.md)。

## 2. 離線包內容

| 檔案 | 用途 |
| --- | --- |
| `rdma-demo-image.tar` | app 的 Docker 映像檔(`rdma-demo:latest`),用 `docker load` 載入 |
| `docker-compose.yml` | 啟動 app,不需要 build |
| `config.yaml` | **展場要改的設定**:vLLM 位址、欄位標題、是否關思考 |
| `documents/` | 文件;每份一個資料夾,內有 `document.md`、`meta.yaml` |
| `css/app.css` | 網頁的樣式(未壓縮),可以在展場直接改,見 5.1 |
| `docs/` | 本手冊、架構、NVMe-oF 設定步驟 |
| `deploy/` | 兩台 vLLM 伺服器用的 compose 檔 |

離線包**不含** vLLM 映像檔(`vllm/vllm-openai:v0.28.0`)與模型(`unsloth/Qwen3.8-27B-FP8`),它們太大,已經在兩台伺服器上(模型在 `./hf-cache`)。換新伺服器時,要先在有網路的地方準備好這兩樣。

## 3. 出發前:做離線包(在有網路的開發電腦)

```bash
cd rdmademo
bash scripts/build_image.sh
```

產生 `offline/rdma-demo-offline/` 資料夾與 `offline/rdma-demo-offline.tar.gz`,把其中一個複製到隨身碟。

app 主機**事先**要裝好 Docker(Windows 用 Docker Desktop,Linux 用 Docker Engine + compose plugin);展場沒網路就裝不了。

## 4. 展場:啟動步驟

以下指令在 Linux shell 與 Windows PowerShell 都一樣。

### 4.1 先確認兩台 vLLM 起好了

在伺服器 A(遠端 SSD)上,先確認 NVMe-oF 已連線並掛載(步驟見 [nvme-of-rdma.md](nvme-of-rdma.md)),再起 vLLM:

```bash
findmnt /mnt/remote-bca                     # 要看到遠端碟掛在這裡;沒有就先照 nvme-of-rdma.md 連線、掛載
docker compose -f compose-remote-ssd.yml up -d
```

在伺服器 B(本機 SSD):

```bash
docker compose -f compose-local-ssd.yml up -d
```

模型載入要幾分鐘。確認好了:

```bash
curl http://<伺服器 IP>:8001/v1/models      # 回傳含 unsloth/Qwen3.8-27B-FP8 的 JSON 就是好了
```

### 4.2 在 app 主機取得映像檔

**方式 A:docker pull image**(展場連得到公司 registry 時;image 要先在開發電腦推上去,見專案 README「推到 registry」)

```bash
tar -xzf rdma-demo-offline.tar.gz           # 只需要裡面的 compose、config.yaml、documents/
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

### 4.3 改 `config.yaml` 的 IP

用任何文字編輯器打開 `config.yaml`,把兩條 lane 的 `base_url` 改成展場的 IP,其他不用動:

```yaml
lanes:
  - id: remote
    title: { zh: 快取存在 RDMA 遠端 SSD, en: KV cache on RDMA remote SSD }
    base_url: http://<伺服器 A 的 IP>:8001/v1   # ← 改這裡
    ...
  - id: local
    title: { zh: 快取存在本機 SSD, en: KV cache on local SSD }
    base_url: http://<伺服器 B 的 IP>:8001/v1   # ← 改這裡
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

改完 `config.yaml` 或 `documents/` 之後,**重建容器**才會生效:

```bash
docker compose up -d --force-recreate
```

不要只用 `docker compose restart`:有些編輯器存檔時會換掉整個檔案,容器裡看到的仍是舊內容,重建容器才保證讀到新檔。

重建後 app 會重新暖機(文件已在 SSD 上時,幾秒內完成)。

| 想改什麼 | 改哪裡 |
| --- | --- |
| vLLM 的 IP / port | `config.yaml` 的 `lanes[].base_url` |
| 欄位標題 | `config.yaml` 的 `lanes[].title` |
| 思考開或關 | `config.yaml` 的 `extra_body`(改了會改變 prompt,自動重新暖機) |
| 加 / 換文件 | `documents/<id>/document.md` 與 `meta.yaml`(格式見專案 README 的「文件」一節) |
| 硬體監控的位址、SSD、GPU 數字 | `config.yaml` 的 `lanes[].hardware`(監控服務是各台機器上的 client-rust,port 3899) |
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

**114 接 U160 的 SSD 模式(LMCache)會自動清：** 每次啟動都會先清空遠端分割區上的 `~/kv-ssd/lmcache/`,再啟動容器。開機服務和 `start-ssd.sh` 都會跑到這一步，所以每天開機就等於清過一次。

清完之後要讓網站重新暖機。網站已經暖好的 lane 不會再自動暖機，所以如果只有 114 重開、app 沒有跟著重開，要在 app 主機執行 `docker compose up -d --force-recreate`,否則第一題會整份重算(約 3 分鐘)。展場每天所有機器一起開機時，不必另外處理。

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
| 文件一直「準備中」或「暖機失敗」 | 兩台都連不到 vLLM。`docker compose logs` 會看到 `warmup failed ... retrying`;檢查 `config.yaml` 的 IP、在 app 主機 `curl http://<IP>:8001/v1/models`。修好後不用重啟,下一次重試就會成功 |
| 某一欄顯示 `reset_prefix_cache returned HTTP 404` | 那台 vLLM 沒開 `VLLM_SERVER_DEV_MODE=1`;用 `deploy/` 裡的 compose 檔起 |
| 某一欄 `reset_prefix_cache still busy` | 那台 vLLM 還有請求在跑;等一下再問 |
| 首字時間突然變很慢(5 秒以上) | 快取沒命中、整段重算。確認 vLLM 沒開 MTP(`--speculative-config`),以及伺服器 A 的 `/mnt/remote-bca` 有掛載 |
| LMCache 那台每題 TTFT 幾十秒以上，暖機時 vLLM log 一直出現 `<preempted>` | vLLM 沒加 `--no-async-scheduling`,長文件被一直 preempt,快取只存進一部分。加上參數後重啟 vLLM,並清空 L2(Mooncake 重啟)後重新暖機 |
| LMCache 那台起不來,Mooncake log 有 handshake / RTR 失敗 | RoCE GID index 對不上(cache server 多了 IPv6 link-local 位址)。compose 用 `gid-entry.sh` 自動偵測;仍失敗就在 cache server 執行 `nmcli con mod "<連線名稱>" ipv6.method ignore` 後重開網路 |
| vLLM 起不來,log 寫 `/dev/shm` 空間不足 | 舊的 `vllm_offload_*.mmap` 殘留。確認沒有程序使用(`sudo fuser /dev/shm/vllm_offload_*`)後刪除。`llm-server` 啟動時會自動做這一步 |
| 伺服器 A 的 vLLM 起不來,說 `/mnt/remote-bca/kvoffload` 不存在 | 遠端碟沒掛載(compose 刻意不自動建資料夾,避免寫到本機碟)。照 nvme-of-rdma.md 連線、掛載 |
| 容器一直重啟,log 寫 `PermissionError: ... /app/config.yaml` | app 在容器裡以一般使用者(uid 10001)執行,讀不到權限太嚴的檔案。Linux 上執行 `chmod 644 config.yaml`、`chmod -R a+rX documents` |
| 硬體監控那一欄顯示「監控連不上」 | 那台機器的 client-rust 沒在跑,或 app 主機連不到它的 3899。在 app 主機 `curl http://<IP>:3899/api/mem/dynamic` 確認 |
| 硬體監控沒有 SSD 那一格 | `ssd_mount` 寫的掛載點不在那台機器上(例如遠端碟沒掛載)。在那台機器 `findmnt <掛載點>` 確認 |
| 其他電腦打不開網頁 | app 主機防火牆擋了 8000(見 4.5),或兩台不在同一網段 |
| `docker load` 後 `docker compose up` 還想 build 或下載 | 不是在 `rdma-demo-offline/` 資料夾裡執行,用到了別的 compose 檔 |
