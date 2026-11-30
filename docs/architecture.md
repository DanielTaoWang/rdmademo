# 架構

展場問題:**KV 快取放在 RDMA 遠端 SSD,和放在本機 SSD 一樣快。** 同一個問題同時送給兩台 vLLM,兩台的 KV 快取都只從 SSD 讀,網頁並排顯示各自的首字時間(TTFT)。

## 系統總覽

```mermaid
flowchart LR
  subgraph booth["展場電腦(瀏覽器)"]
    ui["React 網頁<br/>文件選單 · 預設問題 · 兩欄答案 · TTFT"]
  end

  subgraph app["Demo 主機 10.204.16.54"]
    vite["Vite dev :5173<br/>(/api 轉給後端)"]
    api["FastAPI :8000<br/>/api/lanes · /api/documents · /api/chat (SSE)"]
    cfg[("config.yaml<br/>兩條 lane")]
    docs[("documents/&lt;id&gt;/<br/>document.md · meta.yaml")]
    api --- cfg
    api --- docs
  end

  subgraph remote["10.204.16.84 · lane remote<br/>快取存在 RDMA 遠端 SSD"]
    v84["vLLM :8001<br/>Qwen3.8-27B-FP8"]
    gpu84["GPU prefix cache"]
    cpu84["CPU RAM 24 GiB"]
    fs84[("/kvoffload<br/>= /mnt/remote-bca/kvoffload")]
    nvme84["/dev/nvme1n1<br/>nvme-rdma 用戶端"]
    v84 --> gpu84 --> cpu84 --> fs84 --> nvme84
  end

  subgraph target["NVMe-oF target 10.10.10.11:4420"]
    nvmet["nvmet-rdma 匯出"]
    bca[("SSD BCA12212130070001")]
    nvmet --> bca
  end

  subgraph local["10.204.16.114 · lane local<br/>快取存在本機 SSD"]
    v114["vLLM :8001<br/>Qwen3.8-27B-FP8"]
    gpu114["GPU prefix cache"]
    cpu114["CPU RAM 24 GiB"]
    fs114[("/kvoffload<br/>= ./cache-data 本機 NVMe")]
    v114 --> gpu114 --> cpu114 --> fs114
  end

  ui -- "HTTP(dev)" --> vite --> api
  ui -. "HTTP(Docker 版直接連 :8000)" .-> api
  api -- "POST /reset_prefix_cache → POST /v1/chat/completions (stream)" --> v84
  api -- "POST /reset_prefix_cache → POST /v1/chat/completions (stream)" --> v114
  nvme84 == "RoCE(RDMA)" ==> nvmet
```

- **Demo 主機:** 只有後端知道端點網址;網頁只打 `/api/*`。開發時由 Vite 轉發,Docker 版由 FastAPI 直接送出建好的前端。
- **兩台 vLLM 設定相同,**只差 `/kvoffload` 掛在哪:84 掛遠端碟(`deploy/compose-remote-ssd.yml`),114 掛本機資料夾(`deploy/compose-local-ssd.yml`)。
- **快取分三層**(vLLM `OffloadingConnector` + `TieringOffloadingSpec`):GPU → CPU RAM → fs(SSD)。fs 層的檔案不會自動刪除。
- **遠端碟:** target 用 nvmet-rdma 把整顆 SSD 匯出,84 用 `nvme-rdma` 連上後當成本機區塊裝置掛載;匯出期間 target 端不可掛載同一個檔案系統。設定步驟見 [nvme-of-rdma.md](nvme-of-rdma.md)。

## 一次提問

```mermaid
sequenceDiagram
  participant B as 瀏覽器
  participant A as FastAPI
  participant R as vLLM 84(遠端 SSD)
  participant L as vLLM 114(本機 SSD)

  B->>A: POST /api/chat(文件 id、問題)
  Note over A,L: 清快取(兩台同時,全部成功才往下)
  par 84
    loop 回 success:false 就每 0.1 s 重試,最多 10 s
      A->>R: POST /reset_prefix_cache?reset_external=true
      R-->>A: 200 success: true
    end
  and 114
    loop 回 success:false 就每 0.1 s 重試,最多 10 s
      A->>L: POST /reset_prefix_cache?reset_external=true
      L-->>A: 200 success: true
    end
  end
  Note over R,L: GPU 與 CPU RAM 已清空,只剩 SSD 上的 KV
  Note over A,L: → 提問(兩台同時,各自從送出這一刻開始算 TTFT)
  par 84
    A->>R: POST /v1/chat/completions(stream)<br/>system = 整份文件,user = 問題
    R-->>R: 從遠端 SSD 讀 KV(產品規格書 17.1 GB),重算最後未滿一格
    R-->>A: 第一個 token
    A-->>B: SSE ttft(remote)
    R-->>A: 後續 token … [DONE]
    A-->>B: SSE content … done(remote)
  and 114
    A->>L: POST /v1/chat/completions(stream)
    L-->>L: 從本機 SSD 讀 KV
    L-->>A: 第一個 token
    A-->>B: SSE ttft(local)
    L-->>A: 後續 token … [DONE]
    A-->>B: SSE content … done(local)
  end
```

- **每題獨立:** 不送前面的對話,每題的 prompt 都是「整份文件 + 這一題」。
- **清快取是必要的:** 不清的話第二次問同一份文件會直接命中 GPU(約 0.3 s),量不到 SSD。
- **TTFT 不含清快取的時間,**出現第一個 token 就顯示。
- **清快取失敗只影響那一台:** 10 秒內清不掉(或端點沒開 dev mode 回 404),那一欄顯示錯誤、不送問題,另一台照常回答。
- **reset 打在伺服器根路徑**(`http://…:8001/reset_prefix_cache`),chat 打在 `/v1` 底下。

## 啟動時暖機

後端啟動時,把每份文件送給每條 `role: cached` 的 lane 各算一次,文件的 KV 因此寫進兩台的 SSD(產品規格書約 42 GB;每題實際從 SSD 載入的只有 17.1 GB)。暖機完成前,文件選單顯示「準備中」。每台各自暖機、各自重試:某台失敗(例如 vLLM 還在載入模型、或整台關機)時,那一台每 10 秒重試到成功,所以 app 和 vLLM 誰先起都可以。**只要有一台暖機成功,文件就可以提問**;沒暖機好的那台不會被送出請求,它那一欄直接顯示「連線不上」(連不到)或「這台還沒暖機完成」(連得到但出錯),不會拖慢另一台。

## 必要的 vLLM 設定

| 設定 | 原因 |
| --- | --- |
| `--enable-prefix-caching --mamba-cache-mode align` | 混合模型(含 mamba 層)要這樣才能存取 prefix 快取;block 大小 784 tokens |
| `--kv-transfer-config` Tiering(CPU 24 GiB + fs `/kvoffload`) | 讓快取寫到 SSD |
| `VLLM_SERVER_DEV_MODE=1` | 開放 `/reset_prefix_cache` |
| 不開 MTP(`--speculative-config`) | 開著時 SSD 命中會少格,某些長度完全不命中 |
| 請求帶 `chat_template_kwargs.enable_thinking: false` | 關思考;改了會改變 prompt 前綴(從第 3 個 token 就不同),要重新暖機 |
| 用 `LMCacheMPConnector` 時加 `--no-async-scheduling` | vLLM 0.28 在 `align` 模式加 async scheduling 時，每段 prefill 都會漏 GPU KV,長文件被一直 preempt,存進 L2 的不完整 |
| 用 `LMCacheMPConnector` 時，網站的 lane 設 `lmcache_url` | `reset_prefix_cache` 清不到 LMCache 的 L1(LLM server 的 RAM),要另外 `POST /cache/clear` |
