# RDMA KV Cache Demo

展場用的對比網站:同一個提問同時送到兩個推論端點,一個有接 RDMA 遠端 KV cache(有快取欄)、一個沒有(無快取欄),讓觀眾親眼看到回話速度的差距。用詞見 [`CONTEXT.md`](CONTEXT.md),規格見 [`.scratch/demo-site/spec.md`](.scratch/demo-site/spec.md),架構圖見 [`docs/architecture.md`](docs/architecture.md)。

## 啟動(Docker)

```bash
cp config.example.yaml config.yaml   # 填入兩個推論端點
docker compose up --build
```

開啟 <http://localhost:8000>。`config.yaml` 與 `documents/` 以 volume 掛進容器,修改後重啟容器即可生效。後端啟動時會自動把每份文件送給有快取欄暖機,完成前,文件選單會顯示「準備中」。

端點若跑在 Docker 主機上,`base_url` 請用 `host.docker.internal`,不要用 `127.0.0.1`。

## 設定檔 `config.yaml`

| 欄位 | 說明 |
| --- | --- |
| `documents_dir` | 文件資料夾,相對於設定檔所在位置 |
| `temperature` | 預設 0 |
| `warmup_timeout` | 端點多少秒沒回應就判定該文件暖機失敗,預設 300 |
| `extra_body` | 原樣附在每個送往端點的請求上。思考強度用 `reasoning_effort: low` |
| `lanes[].id` | 欄位代號 |
| `lanes[].role` | `cached`(有快取欄,會暖機)或 `uncached`(無快取欄) |
| `lanes[].title` | 欄位標題,`zh` 與 `en` 各一 |
| `lanes[].base_url` | OpenAI 相容 API 網址,含 `/v1` |
| `lanes[].model` | 模型名稱 |
| `lanes[].api_key` | 可留空 |
| `lanes[].reset_prefix_cache` | 每次提問前清掉端點 GPU 與 CPU 層的快取,只留 SSD 等儲存層,讓有快取欄一定從儲存層讀回。端點的 vLLM 要設 `VLLM_SERVER_DEV_MODE=1`。預設 false |
| `lanes[].keep_cpu_cache` | 搭配 `reset_prefix_cache`:只清 GPU,保留 CPU 層,用於比 CPU RAM 快取的端點。預設 false |
| `lanes[].random_cache_salt` | 每次請求帶隨機 `cache_salt`,讓這一欄永遠從頭算,不會命中任何快取。預設 false |
| `cache_reset_timeout` | 端點回報忙碌(`success: false`)時,清除快取最多重試幾秒,預設 10。逾時則該欄顯示錯誤 |

端點網址與 API key 只存在後端,不會送到瀏覽器。不設 `max_tokens`。

## 文件

`documents/<id>/` 底下放兩個檔案:

- `document.md`:英文內文。整份會成為 system 訊息,約 15k tokens 時差距最明顯。
- `meta.yaml`:中英標題與預設問題。

```yaml
title:
  zh: 時光機器
  en: The Time Machine
questions:
  - zh: "時間旅人如何解釋時間是第四維度?"
    en: "How does the Time Traveller explain time as the fourth dimension?"
```

`art-of-war`、`sherlock-holmes`、`time-machine` 是 Project Gutenberg 的公版書節錄,只是佔位用。

### 從產品規格書 JSON 產生文件

`innodisk-datasheets` 由 `scripts/build_datasheets.py` 從規格書 JSON 產生。拿到新的 JSON 時,全部放進同一個資料夾再重跑,`document.md` 會整份重寫,`meta.yaml` 不動:

```bash
uv run --project backend python scripts/build_datasheets.py <JSON 資料夾> [文件 id,預設 innodisk-datasheets]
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

| 快取放在 | `--kv-transfer-config` | 其他 | 該欄的 `config.yaml` |
| --- | --- | --- | --- |
| SSD | 見下方 SSD | `VLLM_SERVER_DEV_MODE=1`、`./cache-data:/kvoffload` | `reset_prefix_cache: true` |
| CPU RAM | 見下方 CPU RAM | `VLLM_SERVER_DEV_MODE=1` | `reset_prefix_cache: true`、`keep_cpu_cache: true` |
| 無快取 | 不加 | | `random_cache_salt: true` |

SSD:

```json
{"kv_connector":"OffloadingConnector","kv_role":"kv_both","kv_connector_extra_config":{"spec_name":"TieringOffloadingSpec","cpu_bytes_to_use":25769803776,"eviction_policy":"lru","secondary_tiers":[{"type":"fs","root_dir":"/kvoffload"}]}}
```

CPU RAM:

```json
{"kv_connector":"OffloadingConnector","kv_role":"kv_both","kv_connector_extra_config":{"spec_name":"CPUOffloadingSpec","cpu_bytes_to_use":25769803776,"eviction_policy":"lru"}}
```

每次提問前,網站會對 `reset_prefix_cache` 的欄呼叫 `POST /reset_prefix_cache`(需要 `VLLM_SERVER_DEV_MODE=1`):SSD 欄清掉 GPU 與 CPU 層,只留 SSD;CPU RAM 欄只清 GPU。這樣每一題都真的從要展示的那一層讀回,而不是從 GPU 記憶體。無快取欄每次帶不同的 `cache_salt`,任何快取都對不上。

維運:

- **SSD 快取不會自動清除**,一題約寫入 0.2 GB,一份新文件約 2.5 GB。展場前與每天收攤後,先停 vLLM,清空 `./cache-data`,再啟動。
- **先起 vLLM,再起網站。** 網站啟動時暖機,把文件寫進快取;vLLM 之後才重啟的話,要重啟網站再暖機一次。
- vLLM 被強制停掉時,`/dev/shm` 會留下 `vllm_offload_*.mmap`(每個 24 GB),下次啟動會因空間不足失敗。確認沒有程序使用(`fuser`)後刪除。
- 提示順序固定為:system 放文件全文,接著是對話歷史,user 放提問加回答語言指示。快取只認完全相同的開頭,所以中英介面共用同一份暖機好的快取。

四種設定的完整 compose 在 [`deploy/`](deploy/):`compose-local-ssd.yml`、`compose-remote-ssd.yml`、`compose-local-ram.yml`、`compose-no-cache.yml`,用 `sudo docker compose -f <檔名> up -d` 啟動,換設定前先 `down`。

遠端 SSD 透過 NVMe-oF(RDMA)掛成本機碟的步驟見 [`docs/nvme-of-rdma.md`](docs/nvme-of-rdma.md)。

實測與細節見 [`.scratch/endpoint-config/issues/01-endpoint-cache-parameters.md`](.scratch/endpoint-config/issues/01-endpoint-cache-parameters.md)。

## 開發

需要 [uv](https://docs.astral.sh/uv/) 與 Node 22。沒有 GPU 時,用模擬端點代替:

```bash
cp config.example.yaml config.yaml        # 預設指向 18001 / 18002 的模擬端點

cd backend && uv sync
uv run python mock_endpoint.py --port 18001 --ttft 0.4 --reasoning   # 有快取欄
uv run python mock_endpoint.py --port 18002 --ttft 6 --reasoning     # 無快取欄
uv run python start.py                   # 後端 http://localhost:8000,改程式或 config.yaml 會自動重啟

cd frontend && npm install && npm run dev  # http://localhost:5173,/api 轉給 8000
```

`start.py` 在哪個目錄執行都可以,選項有 `--port`、`--config`、`--no-reload`。前端先 `npm run build` 過的話,8000 也直接提供網頁。

`mock_endpoint.py --help` 列出其他選項:輸出速度、回傳錯誤、永不回應。

## 測試

```bash
cd backend && uv run pytest            # 後端 API
cd frontend && npm run test:e2e        # Playwright,自動啟動模擬端點、後端與 Vite
```
