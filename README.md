# RDMA KV Cache Demo

展場用的對比網站:同一個提問同時送到兩個推論端點,一個的 KV 快取存在 RDMA 遠端 SSD、一個存在本機 SSD,讓觀眾親眼看到遠端快取和本機一樣快。用詞見 [`CONTEXT.md`](CONTEXT.md),規格見 [`.scratch/demo-site/spec.md`](.scratch/demo-site/spec.md),架構圖見 [`docs/architecture.md`](docs/architecture.md),展場離線部署與操作見 [`docs/operations.md`](docs/operations.md)。

## 1. 開發

需要 [uv](https://docs.astral.sh/uv/) 與 Node 22。

### 若有架好的 vLLM server (需兩個端點)

網站設定有兩份，依兩台 LLM server 起的模式選一份(兩邊要一致，見 [`deploy/lmcache/`](deploy/lmcache/)):

| 參數 | 設定檔 | 兩台 LLM server 的模式 | 欄位標題 |
| --- | --- | --- | --- |
| `ram` | `config.ram.yaml` | 114 `ram`、72 `ram-local` | 快取存在遠端 RAM / 本機 RAM |
| `ssd` | `config.ssd.yaml` | 114 `ssd`、72 `ssd-local` | 快取存在遠端 SSD / 本機 SSD |

先確認 `base_url` 連得到(`curl http://<IP>:8001/v1/models`)。

```bash
cd backend && uv sync
uv run python start.py ram                   # 後端 http://localhost:8000,讀 ../config.ram.yaml(SSD 用 ssd)

cd frontend && npm install && npm run dev    # 網頁 http://localhost:5173,/api 轉給 8000
```

- `start.py` 改程式或設定檔會自動重啟;選項有 `--port`、`--config`、`--no-reload`。
- 後端啟動後會先暖機,文件選單顯示「準備中」,完成後才能提問。
- Vite 已設 `host: true`,區網其他電腦可以用 `http://<本機 IP>:5173` 打開(Windows 防火牆要放行 5173)。

### 用模擬端點 (沒有 vLLM server 時)

`config.example.yaml` 指向 18001 / 18002 的模擬端點。不要拿它覆蓋 `config.ram.yaml` / `config.ssd.yaml`(那是展場設定),用 `--config` 指定即可:

```bash
cd backend
uv run python mock_endpoint.py --port 18001 --ttft 0.4 --reasoning   # 模擬的快取欄
uv run python mock_endpoint.py --port 18002 --ttft 6 --reasoning     # 模擬的無快取欄
uv run python start.py --config ../config.example.yaml

cd frontend && npm run dev
```

`mock_endpoint.py --help` 列出其他選項:輸出速度、回傳錯誤、永不回應。

### 測試

```bash
cd backend && uv run pytest && uv run pyright    # 後端 API 與型別
cd frontend && npm run lint && npm run test:e2e   # Playwright,自動啟動模擬端點、後端與 Vite
```

## 2. 打包成 Docker image

網站設定(`config.ram.yaml`、`config.ssd.yaml`)**不在 image 裡**,執行時由外面掛進去,所以換 IP 不用重新打包。用哪一份由 `DEMO_MODE` 決定(`ram` 或 `ssd`,不給就是 `ram`)。

### build 產生 image 與 image 檔

```bash
bash scripts/build_image.sh
```

一次做完三件事:

1. `docker compose build`:在本機 Docker 產生 image `rdma-demo:latest`。
2. `docker save`:把 image 存成實體檔 `offline/rdma-demo-offline/rdma-demo-image.tar`,並從 image 取出網頁的 `css/`。
3. 把展場需要的其他檔案放進同一個資料夾,並壓成 `offline/rdma-demo-offline.tar.gz`(約 68 MB)。

| 檔案 | 用途 |
| --- | --- |
| `rdma-demo-image.tar` | `docker save` 存下的 `rdma-demo:latest` |
| `docker-compose.yml` | 只跑 image、不 build(來源:`deploy/offline/docker-compose.yml`) |
| `config.ram.yaml`、`config.ssd.yaml`、`documents/` | 目前的設定與文件,到展場再改 |
| `css/app.css` | 網頁樣式(未壓縮),compose 掛進容器,展場可直接改、重新整理就生效 |
| `README.md` | 展場使用說明(來源:`deploy/offline/README.md`),只寫展場怎麼用。本文件和 `docs/` 是給開發看的，不放進離線包 |

build 完可以先在本機試跑:`docker compose up -d`,開 <http://localhost:8000>。

### 推到 registry(展場要用 docker pull 時)

把剛 build 好的 image 加上 registry 的名稱再推上去:

```bash
docker login <registry>
docker tag rdma-demo:latest <registry>/rdma-demo:<版本>
docker push <registry>/rdma-demo:<版本>
```

`<版本>` 建議用日期或版號(例如 `2026.11.05`),不要只用 `latest`,展場才確定拿到的是哪一版。

## 3. 在展場使用

完整的展場手冊(含架構圖、每天開展前清快取、疑難排解)見 [`docs/operations.md`](docs/operations.md),離線包裡也有一份。以下是重點步驟。

**事前準備:** app 主機要先裝好 Docker(展場沒網路就裝不了);兩台 vLLM 伺服器照 [端點需求](#端點需求) 起好,`curl http://<伺服器 IP>:8001/v1/models` 有回應。app 和 vLLM 誰先起都可以,暖機失敗會每 10 秒自動重試。

### 方式 A:docker pull image(展場連得到 registry 時)

在 app 主機準備一個資料夾,放 `docker-compose.yml`(用 `deploy/offline/docker-compose.yml`)、`config.ram.yaml`、`config.ssd.yaml`、`documents/`(離線包解開後就是這個樣子,不需要裡面的 `rdma-demo-image.tar`),再加一個 `.env` 指定 image 和模式:

```bash
cd rdma-demo-offline
printf 'DEMO_IMAGE=<registry>/rdma-demo:<版本>\nDEMO_MODE=ram\n' > .env   # SSD 就寫 DEMO_MODE=ssd
docker login <registry>
docker compose pull
# 編輯 config.ram.yaml / config.ssd.yaml 的 base_url
docker compose up -d
```

compose 會自動讀同資料夾的 `.env`,之後的 `up`、`down`、`ps` 都不用再指定 image 和模式。

### 方式 B:從檔案起(離線包,不需網路)

```bash
tar -xzf rdma-demo-offline.tar.gz
cd rdma-demo-offline
docker load -i rdma-demo-image.tar     # Loaded image: rdma-demo:latest
# 編輯 config.ram.yaml / config.ssd.yaml:兩條 lane 的 base_url 改成展場的 vLLM IP(保留結尾 /v1)
echo DEMO_MODE=ram > .env              # SSD 就寫 DEMO_MODE=ssd;不寫就是 ram
docker compose up -d
```

換模式：改 `.env` 的 `DEMO_MODE`,再 `docker compose up -d --force-recreate`(兩台 LLM server 也要換成對應的模式)。

### 啟動後

| 要做什麼 | 指令(在 compose 檔所在資料夾) |
| --- | --- |
| 開網頁 | app 主機 <http://localhost:8000>;其他電腦 `http://<app 主機 IP>:8000`(防火牆放行 8000) |
| 看狀態 | `docker compose ps`,一陣子後顯示 `(healthy)` |
| 看暖機進度與錯誤 | `docker compose logs -f` |
| 改了設定檔、`DEMO_MODE` 或 `documents/` | `docker compose up -d --force-recreate`(不要只用 `restart`,可能讀到舊檔) |
| 停止 / 啟動 | `docker compose down` / `docker compose up -d` |

- vLLM 若跑在 app 主機本身,`base_url` 用 `host.docker.internal`,不要用 `127.0.0.1`。
- 容器設了 `restart: unless-stopped`,電腦重開後會自己起來。
- Linux 上設定檔與 `documents/` 要讓一般使用者讀得到(`chmod 644 config.*.yaml`),否則容器會一直重啟。

---

以下是參考資料。

## 設定檔 `config.ram.yaml` / `config.ssd.yaml`

兩份欄位相同，只差欄位標題和 local lane 有沒有 `lmcache_url`。

| 欄位 | 說明 |
| --- | --- |
| `documents_dir` | 文件資料夾,相對於設定檔所在位置 |
| `default_document` | 打開網頁時預設選的文件 id,也最先暖機;不設就是 id 排序第一份 |
| `temperature` | 預設 0 |
| `warmup_timeout` | 端點多少秒沒回應就判定該文件暖機失敗,預設 300 |
| `warmup_retry_interval` | 暖機失敗的文件隔幾秒重試(一直重試到成功,所以 app 可以比 vLLM 先起),預設 10 |
| `extra_body` | 原樣附在每個送往端點的請求上。思考強度用 `reasoning_effort: low` |
| `lanes[].id` | 欄位代號 |
| `lanes[].role` | `cached`(有快取欄,會暖機)或 `uncached`(無快取欄) |
| `lanes[].title` | 欄位標題,`zh` 與 `en` 各一 |
| `lanes[].base_url` | OpenAI 相容 API 網址,含 `/v1` |
| `lanes[].model` | 模型名稱 |
| `lanes[].api_key` | 可留空 |
| `lanes[].reset_prefix_cache` | 每次提問前清掉端點 GPU 與 CPU 層的快取,只留 SSD 等儲存層,讓有快取欄一定從儲存層讀回。端點的 vLLM 要設 `VLLM_SERVER_DEV_MODE=1`。預設 false |
| `lanes[].keep_cpu_cache` | 搭配 `reset_prefix_cache`:只清 GPU,保留 CPU 層,用於比 CPU RAM 快取的端點。預設 false |
| `lanes[].lmcache_url` | 搭配 `reset_prefix_cache`:清完 GPU 再清這台 LMCache server 的 L1(LLM server 的 RAM),只留 L2(遠端 SSD 或 RAM),例如 `http://10.204.16.114:8080`(`lmcache server --http-port`)。用 `LMCacheMPConnector` 的端點要設,否則可能從本機 RAM 回答。預設不清 |
| `lanes[].random_cache_salt` | 每次請求帶隨機 `cache_salt`,讓這一欄永遠從頭算,不會命中任何快取。預設 false |
| `lanes[].hardware.monitor_url` | 這台機器的 client-rust 監控服務,例如 `http://10.204.16.114:3899`。網頁每秒顯示 CPU 使用率、記憶體與 SSD 用量;不設 `hardware` 就不顯示這一欄的硬體 |
| `lanes[].hardware.ssd_mount` | 放 KV 快取的檔案系統掛載點(遠端欄 `/mnt/remote-bca`,本機欄 `cache-data` 所在的 `/`) |
| `lanes[].hardware.gpu` | 選填,照抄顯示:`{ name, used_gib, total_gib }`(`name` 可省略)。vLLM 啟動時一次預留顯示記憶體,用量固定,所以不即時讀取;換顯卡或改 `--gpu-memory-utilization` 時用 `nvidia-smi` 重量一次 |
| `hardware_interval` | 後端每幾秒向各台監控服務取一次資料(所有開著的網頁共用),預設 1 |
| `cache_reset_timeout` | 端點回報忙碌(`success: false`)時,清除快取最多重試幾秒,預設 10。逾時則該欄顯示錯誤 |

端點網址與 API key 只存在後端,不會送到瀏覽器。不設 `max_tokens`。

## 文件

`documents/<id>/` 底下放兩個檔案:

- `document.md`:英文內文。整份會成為 system 訊息,約 15k tokens 時差距最明顯。
- `meta.yaml`:中英標題、預設問題,選填的 `cache_size_gb`(這份文件的快取大小,顯示在硬體監控每條快取 lane 的標題旁,要自己量了填),以及選填的 `answer_style`(一句英文,接在每個問題後面,例如限制回答長度;不在文本裡,改了不用重新暖機)。

```yaml
title:
  zh: Innodisk 產品規格書
  en: Innodisk Product Datasheets
questions:
  - zh: 哪一款功耗最低?各款的最大功耗是多少?
    en: Which module draws the least power, and what is each one's maximum power consumption?
cache_size_gb: 17.1
answer_style: Keep the answer concise, within 100 words (or 100 Chinese characters).
```

### 從產品規格書 JSON 產生文件

`innodisk-datasheets` 由 `scripts/build_datasheets.py` 從規格書 JSON 產生。拿到新的 JSON 時,全部放進同一個資料夾再重跑,`document.md` 會整份重寫,`meta.yaml` 不動。文本預設重複 14.6 次(`--copies`,小數部分是再接一份的前幾款型號),只為了把快取撐大:約 25.9 萬 tokens、330 格,每題從 SSD 載入 17.1 GB,從零暖機約 3 分鐘;只剩約 2,700 tokens 給問題和回答。這已貼近模型原生上限,compose 因此設 `--max-model-len 262144`、`--gpu-memory-utilization 0.99`(48 GB 卡剛好 341 格):

```bash
uv run --project backend python scripts/build_datasheets.py <JSON 資料夾> [文件 id,預設 innodisk-datasheets] [--copies N]
```

轉換規則是純程式、不經 AI,同一批 JSON 每次產生的文本一字不差(文本改一個字,快取就得重新暖機):

- 依 `metadata.category` 分節,類別與型號照字母排序;每個型號一節,依序為 Highlight features、Specifications、Notes、Ordering information,空的略過。
- 規格名稱沿用規格書原文:從 `embedding_text` 中 `field` 為 `specs.<key>` 的那筆,去掉開頭的「類別 型號 」,取第一個 `: ` 之前的字(`LAN EGPL-21N1 Input I/F: PCI Express 2.1 x2` → `Input I/F`)。找不到時才用 `input_if` → `Input if`。
- 多行的值以 ` / ` 接成一行。
- 不放進文本:`embedding_text`(與規格重複)、`metadata`、`images`、`warnings`(給資料維護者看的中文備註,模型會把它當產品資訊)。

文件太短時看不出快取差距:每格快取 784 tokens,一個型號約 700 tokens,約 20 個型號才到 15k tokens。重跑後重啟後端,新文件才會出現在選單並暖機。

## 端點需求

推論端點是 vLLM v0.28.0(`unsloth/Qwen3.8-27B-FP8`)。依這一欄要展示的快取放在哪一層,有三種設定。三種都一樣的部分:

- 保留 `--enable-prefix-caching --mamba-cache-mode align`。不要用 `--no-enable-prefix-caching`;`all` 模式這個模型不支援,vLLM 會自動退回 `align`。
- **不要開 MTP(`--speculative-config`)。** 開著時,某些提問長度從 SSD 讀了資料卻完全不命中,整段重算。
- 一欄一台 vLLM(或一張 GPU)。兩欄共用一張 GPU 時,同時送出會互搶運算,有快取欄也會變慢。
- **用 `LMCacheMPConnector` 的端點要加 `--no-async-scheduling`。** vLLM 0.28 有個 bug:`align` 模式加上 async scheduling(預設開)時,每段 prefill 都會漏 GPU KV,長文件算到一半就被 preempt、存進 L2 的不完整,TTFT 會到 60–140 s。`OffloadingConnector` 的設定目前沒看到這個問題。細節見下方的實測記錄。
- **LMCache 的 L2 放 SSD 時用 `fs_native`,不要用 `fs`。** 例如 `{"type":"fs_native","base_path":"/l2","use_odirect":true,"num_workers":16}`。`fs` 一次只讀一個檔，讀 16 GiB 只有 3.3 GiB/s,TTFT 約 8 s;`fs_native` 約 6 GiB/s,TTFT 約 5.5 s。

| 快取放在 | `--kv-transfer-config` | 其他 | 網站設定檔的那一欄 |
| --- | --- | --- | --- |
| SSD | 見下方 SSD | `VLLM_SERVER_DEV_MODE=1`、`./cache-data:/kvoffload` | `reset_prefix_cache: true` |
| CPU RAM | 見下方 CPU RAM | `VLLM_SERVER_DEV_MODE=1` | `reset_prefix_cache: true`、`keep_cpu_cache: true` |
| LMCache L2(遠端 SSD / RAM、本機 SSD) | `LMCacheMPConnector`,見 [`deploy/lmcache/`](deploy/lmcache/) | `VLLM_SERVER_DEV_MODE=1`、`--no-async-scheduling` | `reset_prefix_cache: true`、`lmcache_url` |
| LMCache 只有 L1(本機 RAM) | `deploy/lmcache/` 的 `ram-local` | 同上 | `reset_prefix_cache: true`,不設 `lmcache_url` |
| 無快取 | 不加 | | `random_cache_salt: true` |

SSD:

```json
{"kv_connector":"OffloadingConnector","kv_role":"kv_both","kv_connector_extra_config":{"spec_name":"TieringOffloadingSpec","cpu_bytes_to_use":25769803776,"eviction_policy":"lru","secondary_tiers":[{"type":"fs","root_dir":"/kvoffload"}]}}
```

CPU RAM(50 GiB:產品規格書存進 RAM 約 42.7 GB,放不下時 LRU 先丟文件開頭,整份就接不上):

```json
{"kv_connector":"OffloadingConnector","kv_role":"kv_both","kv_connector_extra_config":{"spec_name":"CPUOffloadingSpec","cpu_bytes_to_use":53687091200,"eviction_policy":"lru"}}
```

每次提問前,網站會對 `reset_prefix_cache` 的欄呼叫 `POST /reset_prefix_cache`(需要 `VLLM_SERVER_DEV_MODE=1`):SSD 欄清掉 GPU 與 CPU 層,只留 SSD;CPU RAM 欄只清 GPU。這樣每一題都真的從要展示的那一層讀回,而不是從 GPU 記憶體。無快取欄每次帶不同的 `cache_salt`,任何快取都對不上。

維運:

- **SSD 快取不會自動清除**,一題約寫入 0.2 GB,一份新文件約 3 GB(產品規格書約 42 GB;SSD 上一頁一個 51.4 MB 的檔案,暖機寫入的頁數約是格數的 2.5 倍)。展場前與每天收攤後,先停 vLLM,清空 `./cache-data`,再啟動。
- **清過 SSD 快取後要重新暖機:** 網站重啟(`docker compose up -d --force-recreate`)就會把文件再寫進快取。只是重啟 vLLM 不用,SSD 上的快取還在。
- vLLM 被強制停掉時,`/dev/shm` 會留下 `vllm_offload_*.mmap`(SSD 設定每個 24 GiB,RAM 設定 50 GiB),下次啟動會因空間不足失敗。確認沒有程序使用(`fuser`)後刪除。
- 提示順序固定為:system 放文件全文,user 放提問加固定的回答語言指示(用提問的語言回答,中文一律繁體;右上角的語言切換只改網頁介面,不改提示);每題獨立,不帶前面的對話。快取只認完全相同的開頭,所以中英介面共用同一份暖機好的快取。

四種設定的完整 compose 在 [`deploy/`](deploy/):`compose-local-ssd.yml`、`compose-remote-ssd.yml`、`compose-local-ram.yml`、`compose-no-cache.yml`,用 `sudo docker compose -f <檔名> up -d` 啟動,換設定前先 `down`。

遠端 SSD 透過 NVMe-oF(RDMA)掛成本機碟的步驟見 [`docs/nvme-of-rdma.md`](docs/nvme-of-rdma.md)。

實測與細節見 [`.scratch/endpoint-config/issues/01-endpoint-cache-parameters.md`](.scratch/endpoint-config/issues/01-endpoint-cache-parameters.md)。114 接 U160 的 LMCache 實測、遇到的問題和解法，在其中「遠端 RAM」和「遠端 SSD」兩節。量測用的腳本在 [`scripts/probes/`](scripts/probes/)。
