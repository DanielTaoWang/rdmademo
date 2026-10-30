# RDMA KV Cache Demo

展場用的對比網站:同一個提問同時送到兩個推論端點,一個有接 RDMA 遠端 KV cache(有快取欄)、一個沒有(無快取欄),讓觀眾親眼看到回話速度的差距。用詞見 [`CONTEXT.md`](CONTEXT.md),規格見 [`.scratch/demo-site/spec.md`](.scratch/demo-site/spec.md)。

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

目前的三份文件是 Project Gutenberg 的公版書節錄,只是佔位用。

## 端點需求

demo 能否成立,取決於兩個端點的快取設定。網站本身無法偵測,只能靠部署時確認:

- **無快取欄不可命中 GPU 上的 prefix cache。** vLLM 預設開啟 automatic prefix caching。多輪對話,或同一份文件被再次提問時,端點會直接沿用 GPU 上算過的 KV,TTFT 從數秒降到約 0.1 s,兩欄就看不出差距。
- **有快取欄的速度應該來自遠端快取,而不是 GPU。** 如果 GPU 上的 prefix cache 大到能留住文件,觀眾看到的就是 GPU 的速度。
- 提示順序固定為:system 放文件全文,接著是對話歷史,user 放提問加回答語言指示。快取只認完全相同的開頭,所以中英介面共用同一份暖機好的快取。

具體參數(關閉 prefix cache,或模擬 GPU 不足)尚未定案,見 [`.scratch/endpoint-config/issues/01-endpoint-cache-parameters.md`](.scratch/endpoint-config/issues/01-endpoint-cache-parameters.md)。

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
