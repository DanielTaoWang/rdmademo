# 架構

展場問題:**KV 快取放在 RDMA 遠端，和放在本機一樣快。** 同一個問題同時送給兩台 vLLM,每題先清掉 GPU(與 LMCache 的中轉 RAM),兩台都只能從各自的快取層讀 KV,網頁並排顯示各自的首字時間(TTFT)。

## 展示模式

快取層有兩種，展場選一種展示，三台機器要一致:

| 模式 | 遠端 lane(114) | 本機 lane(72) | 網站設定 |
| --- | --- | --- | --- |
| RAM | LMCache L2 = U160 的 RAM(Mooncake over RDMA),`ram` | LMCache L1 = 72 的 RAM,`ram-local` | `config.ram.yaml` |
| SSD | LMCache L2 = U160 的 SSD(NVMe-oF over RDMA),`ssd` | LMCache L2 = 72 的 NVMe,`ssd-local` | `config.ssd.yaml` |

- **LLM server 的模式**由 `deploy/lmcache/llm-server/install.sh <模式>` 決定，開機服務 `kvcache-llm` 記住，之後每次開機都起同一種。
- **網站的模式**:開發時 `start.py ram|ssd`,Docker 版 `.env` 的 `DEMO_MODE=ram|ssd`(不寫就是 `ram`)。網站不知道 LLM server 實際起了哪一種，兩邊要人工對齊。
- 兩份網站設定只差欄位標題，以及本機 lane 有沒有 `lmcache_url`:本機 RAM 的 KV 就在 L1,清了就沒有快取，所以不設。

## 系統總覽

```mermaid
flowchart LR
  subgraph booth["展場電腦(瀏覽器)"]
    ui["React 網頁<br/>文件選單 · 預設問題 · 兩欄答案 · TTFT · 硬體監控"]
  end

  subgraph s114["10.204.16.114 · app 主機 + lane remote"]
    api["rdma-demo 容器 :8000<br/>FastAPI + 網頁<br/>~/Workspace/daniel/rdma-demo-offline"]
    cfg[("config.ram.yaml / config.ssd.yaml<br/>DEMO_MODE 選一份")]
    v114["vLLM :8001 + LMCache :5555 / :8080<br/>Qwen3.8-27B-FP8"]
    l1a["L1:114 的 RAM 22 GiB(中轉)"]
    mon114["client-rust :3899"]
    api --- cfg
    v114 --> l1a
  end

  subgraph u160["U160 · cache server(RDMA 10.10.10.1)"]
    mc[("Mooncake store<br/>45 GiB RAM")]
    nvmet[("NVMe-oF 匯出<br/>nvme0n1p3")]
  end

  subgraph s72["10.204.16.72 · lane local"]
    v72["vLLM :8001 + LMCache :5555 / :8080<br/>Qwen3.8-27B-FP8"]
    l1b["ram-local:L1 48 GiB<br/>ssd-local:L1 24 GiB + ~/kv-local-ssd"]
    mon72["client-rust :3899"]
    v72 --> l1b
  end

  ui -- "HTTP :8000" --> api
  api -- "清 GPU → 清 L1 → chat (stream)" --> v114
  api -- "清 GPU →(SSD 才清 L1)→ chat (stream)" --> v72
  api -. "每秒" .-> mon114
  api -. "每秒" .-> mon72
  l1a == "ram:Mooncake / ssd:NVMe-oF(100GbE RoCE)" ==> u160
```

- **網址只在後端:** 網頁只打 `/api/*`;開發時由 Vite 轉發,Docker 版由 FastAPI 直接送出建好的前端。
- **兩台 LLM server 用同一份部署檔**(`deploy/lmcache/llm-server`),只差 `config.env`(114 用 `config.env`,72 用 `config.72.env`)。vLLM 參數相同,KV 341 格。
- **快取分層**(LMCache MP server):GPU → L1(本機 RAM)→ L2。遠端模式的 L1 只當中轉(`skip_l1`),KV 存在 U160;本機 RAM 模式沒有 L2,KV 留在 L1。
- **每次啟動 LLM server**(開機服務或 `start-*.sh`)會:停掉 `~/Workspace/daniel` 底下其他有用 GPU 的容器(讓出 GPU;不用 GPU 的 app 不動)、刪掉 `/dev/shm` 沒人用的 `vllm_offload_*.mmap`、SSD 類模式清空 L2。
- **遠端碟:** U160 用 nvmet-rdma 匯出分割區,114 用 `nvme-rdma` 連上後掛在 `~/kv-ssd`;匯出期間 U160 不可掛載同一個檔案系統。
- 舊架構(vLLM `OffloadingConnector`,84 掛遠端碟、114 掛本機碟)的 compose 還在 `deploy/compose-*.yml`。

## 一次提問

```mermaid
sequenceDiagram
  participant B as 瀏覽器
  participant A as FastAPI
  participant R as 114(遠端 lane)
  participant L as 72(本機 lane)

  B->>A: POST /api/chat(文件 id、問題)
  Note over A,L: 清快取(兩台同時，全部成功才往下)
  par 114
    loop 回 success:false 就每 0.1 s 重試，最多 10 s
      A->>R: POST :8001/reset_prefix_cache?reset_external=true
      R-->>A: 200 success: true
    end
    A->>R: POST :8080/cache/clear(lmcache_url)
  and 72
    loop 同上
      A->>L: POST :8001/reset_prefix_cache?reset_external=true
      L-->>A: 200 success: true
    end
    opt SSD 模式(有設 lmcache_url)
      A->>L: POST :8080/cache/clear
    end
  end
  Note over R,L: GPU 已清空;遠端只剩 U160 上的 KV,本機只剩 L1(RAM 模式)或 NVMe(SSD 模式)
  Note over A,L: → 提問(兩台同時，各自從送出這一刻開始算 TTFT)
  par 114
    A->>R: POST /v1/chat/completions(stream)<br/>system = 整份文件,user = 問題
    R-->>R: 從 U160 讀 KV(產品規格書 16.11 GiB)→ L1 → GPU,重算最後未滿一格
    R-->>A: 第一個 token
    A-->>B: SSE ttft(remote)
    R-->>A: 後續 token … [DONE]
    A-->>B: SSE content … done(remote)
  and 72
    A->>L: POST /v1/chat/completions(stream)
    L-->>L: 從本機 RAM 或 NVMe 讀 KV → GPU
    L-->>A: 第一個 token
    A-->>B: SSE ttft(local)
    L-->>A: 後續 token … [DONE]
    A-->>B: SSE content … done(local)
  end
```

- **每題獨立:** 不送前面的對話，每題的 prompt 都是「整份文件 + 這一題」。
- **清快取是必要的:** 不清的話第二次問同一份文件會直接命中 GPU,量不到快取層。`reset_prefix_cache` 清不到 LMCache 的 L1,所以要另外 `POST /cache/clear`。
- **TTFT 不含清快取的時間，**出現第一個 token 就顯示。
- **清快取失敗只影響那一台:** 10 秒內清不掉(或端點沒開 dev mode 回 404),那一欄顯示錯誤、不送問題，另一台照常回答。
- **reset 打在伺服器根路徑**(`http://…:8001/reset_prefix_cache`),chat 打在 `/v1` 底下。

## 啟動時暖機

後端啟動時，把每份文件送給每條 `role: cached` 的 lane 各算一次，文件的 KV 因此存進各自的快取層(產品規格書約 40 GB,含每段一份 mamba 狀態;每題實際讀回的只有 16.11 GiB)。暖機完成前，文件選單顯示「準備中」。每台各自暖機、各自重試：某台失敗(例如 vLLM 還在載入模型、或整台關機)時，那一台每 10 秒重試到成功，所以 app 和 vLLM 誰先起都可以。**只要有一台暖機成功，文件就可以提問**;沒暖機好的那台不會被送出請求，它那一欄直接顯示「連線不上」(連不到)或「這台還沒暖機完成」(連得到但出錯),不會拖慢另一台。

已經暖好的 lane 不會再重新暖機。只重開 LLM server(快取被清空)而 app 沒重開時，要在 app 主機 `docker compose up -d --force-recreate`,否則第一題會整份重算(約 3 分鐘)。

## 必要的 vLLM 設定

| 設定 | 原因 |
| --- | --- |
| `--enable-prefix-caching --mamba-cache-mode align` | 混合模型(含 mamba 層)要這樣才能存取 prefix 快取;block 大小 784 tokens |
| `--kv-transfer-config` `LMCacheMPConnector`(連本機 LMCache server :5555) | KV 交給 LMCache 存進 L1 / L2。舊架構用 `OffloadingConnector` Tiering(CPU 24 GiB + fs `/kvoffload`) |
| LMCache `--chunk-size 784 --separate-object-groups` | 和 vLLM 的 block 大小一致;混合模型的 attention 與 mamba 分開存 |
| `VLLM_SERVER_DEV_MODE=1` | 開放 `/reset_prefix_cache` |
| 不開 MTP(`--speculative-config`) | 開著時 SSD 命中會少格,某些長度完全不命中 |
| 請求帶 `chat_template_kwargs.enable_thinking: false` | 關思考;改了會改變 prompt 前綴(從第 3 個 token 就不同),要重新暖機 |
| 用 `LMCacheMPConnector` 時加 `--no-async-scheduling` | vLLM 0.28 在 `align` 模式加 async scheduling 時，每段 prefill 都會漏 GPU KV,長文件被一直 preempt,存進 L2 的不完整 |
| 用 `LMCacheMPConnector` 時，網站的 lane 設 `lmcache_url` | `reset_prefix_cache` 清不到 LMCache 的 L1(LLM server 的 RAM),要另外 `POST /cache/clear`。本機 RAM 模式例外：不設(KV 就在 L1) |
| L2 放 SSD 時用 `fs_native`(`use_odirect`,`num_workers: 16`) | `fs` 一次只讀一個檔,16 GiB 只有 3.3 GiB/s;`fs_native` 約 6 GiB/s,已接近碟的上限 |
| LMCache 映像加 `LMCACHE_GPU_TEMP_BATCH=1` patch | KV 開到 341 格後 GPU 只剩約 688 MiB,官方固定配 4 × 196 MiB 的暫存區放不下 |
| 遠端 RAM 模式的 L1 用 hugepages,114 為 22 GiB | irdma 以 4 KB 頁登記超過 12 GB 會失敗;hugepages 在 24 GiB 以上 `cudaHostRegister` 失敗(原因未查) |
