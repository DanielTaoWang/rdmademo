# 推論端點的快取參數配置

Status: needs-triage

## 問題

demo 是否成立,取決於推論端點的快取設定。這不屬於 demo 網站的範圍,但要另外討論並定案。

- **有快取欄**:vLLM 的 prefix cache 會把文件的 KV 留在 GPU。demo 一直問同一份文件,每次都從 GPU 命中,觀眾看到的是 GPU 的速度,不是 SSD 或 RDMA 的速度。評測時用 `--kv-cache-memory-bytes` 加輪流送多份文件擠掉舊的,但 demo 無法控制提問順序,這招擋不住。
- **無快取欄**:同理,第二次提問同一份文件會命中 GPU,看不出差異。

## 已驗證做法(2026-10-30,114 上實測)

**有快取欄:vLLM 內建 offload + 每次提問前清掉 GPU 與 CPU 層,只留 SSD。**

- vLLM v0.28.0,`unsloth/Qwen3.8-27B-FP8`,保留 `--enable-prefix-caching` 與 `--mamba-cache-mode align`(hybrid 模型的已驗證組合;不要用 `--no-enable-prefix-caching`,在 hybrid 模型上無人驗證)。
- `--kv-transfer-config '{"kv_connector":"OffloadingConnector","kv_role":"kv_both","kv_connector_extra_config":{"spec_name":"TieringOffloadingSpec","cpu_bytes_to_use":25769803776,"eviction_policy":"lru","secondary_tiers":[{"type":"fs","root_dir":"/kvoffload"}]}}'`,`/kvoffload` 掛在 nvme0n1。
- `VLLM_SERVER_DEV_MODE=1`,開放 `POST /reset_prefix_cache?reset_external=true`。依 0.28.0 原始碼,它清掉 GPU prefix cache 與 offload 的 CPU 層;fs 這類 secondary tier 刻意不清(`v1/kv_offload/tiering/manager.py` 的 `reset_cache`)。
- 不用 LMCache:LMCache 0.5.3 / 0.5.4 的 MP 模式在 hybrid 模型 + vLLM ≥ 0.26 有未修的 bug(LMCache #4701),從硬碟讀回後回答可能錯誤。
- **MTP(`--speculative-config`)必須關閉。** 開著時(2026-11-02 實測):SSD 命中總比可能值少 1–2 格,且某些 prompt 長度(16,831、17,331、18,531、18,831 tokens)固定完全不命中:SSD 讀了 2.8–3.1 GB,排程器卻回報 0,整段重算。關掉 MTP 後,同一組長度全部命中到最後一個完整 block 之前(每次重算 < 784 tokens)。推測與 offload 查詢對 MTP 草稿層(eagle group)多查一格再丟掉的處理,以及 MTP 把每步預填壓到 2,048 tokens 有關,未逐行確認。
- `--mamba-cache-mode all` 不能用:這個模型不支援,vLLM 啟動時自動改回 `align`(日誌:`falling back to 'align' mode`)。
- `offload_prompt_only: false`(也存生成內容)目前開著,無害;多輪測試中帶不帶思考回去差別不大,因為每輪的提問本身就會寫進 SSD。
- vLLM 被強制停掉時,`/dev/shm` 會殘留 `vllm_offload_*.mmap`(每個 24 GB),下次啟動因空間不足失敗;確認沒有程序使用(`fuser`)後刪除。

關掉 MTP 後的多輪實測(每輪提問前清除,一次只送一個請求):

| | 第 1 輪 | 第 2 輪 | 第 3 輪 |
| --- | --- | --- | --- |
| 只帶回答 | 冷 4.91 s | 1.07 s(SSD 命中 14,112,重算 839) | 0.63 s(命中 14,896,重算 164) |
| 帶思考 | 0.78 s(命中 14,112,重算 713) | 0.71 s(命中 14,896,重算 271) | 0.80 s(命中 14,896,重算 517) |

實測(The Time Machine 文件,14,833 tokens,temperature 0):

| 請求 | TTFT | 說明 |
| --- | --- | --- |
| 冷(完整計算) | 5.44 s | 寫入 fs 層 2.51 GB |
| 清除後(從 SSD 讀) | 1.04 s / 1.09 s | fs 層命中 24 個 chunk、讀 1.34 GB;12,800 tokens 由外部快取命中,其餘重算 |
| 不清除(GPU 命中,對照) | 0.48 s | GPU prefix cache 命中 13,600 tokens |

四次的回答逐字相同,從 SSD 讀回的 KV 正確。

`iostat -dmx 1 nvme0n1` 確認是實體讀碟,不是 page cache:請求 2、4 各在 1 秒內讀 1,275 MiB(10,200 次 × 128 KB),與 metrics 的 fs 讀取 1,336,934,400 bytes 完全相同,`%util` 18–22%;請求 1 寫入約 2,390 MiB,與 fs 寫入量相符;請求 3 無讀取。

## 待辦

- 1.04 s 中約 2,000 tokens 是重算(SSD 讀取 1.3 GB 在 1 秒內完成,不是瓶頸);文件長度若對齊 offload 的 block 大小,可能再降低,未測。
- 無快取欄的做法:每次請求帶隨機 `cache_salt`(已實測,同一份文件 5.0 s 冷 vs 0.4 s 命中),或另開一台不接 offload 的 vLLM 並同樣每次清 GPU。
- demo 後端:提問前對有快取欄呼叫 `reset_prefix_cache?reset_external=true`。
- 多欄(SSD / USB / 無快取)需各自一台 vLLM 或 GPU,否則同時送出會互搶運算。
- 定案後寫入 README 的「端點需求」。

## 遠端 SSD(NVMe-oF over RDMA)實測,2026-11-02

10.204.16.84,`deploy/compose-remote-ssd.yml`:遠端碟(對端 10.10.10.11,RoCE)掛在 `/mnt/remote-bca`,`/kvoffload` 指向 `/mnt/remote-bca/kvoffload`;MTP 關閉。每次只送一個請求。

| 從哪裡讀 | TTFT(3 次) |
| --- | --- |
| GPU(不清) | 0.38 / 0.38 / 0.38 s |
| 遠端 SSD(清 GPU+CPU) | 0.52 / 0.53 / 0.51 s |
| 無快取(隨機 salt) | 5.19 / 5.24 / 5.27 s |

- 命中量與 114 本機 SSD 在 8 種長度完全相同(全部命中到最後一個完整 block 之前)。
- `iostat -dmx 1 nvme1n1` 確認是實體讀遠端碟,不是 page cache:每次清除後提問,該秒讀 1,029 MB(1,029 次 × 1 MB),與 metrics 的 fs 讀取 1.08 GB 相符;`r_await` 約 4 ms,`%util` 約 18%,碟和網路都不是瓶頸;其餘時間為 0。
- 待辦:同一台(84)換 `compose-local-ssd.yml` 測本機 NVMe,才能和遠端做同機比較。

## 遠端 RAM(LMCache MP + Mooncake over RDMA)實測,2026-11-27

114(LLM server)接 U160(cache server,RDMA 10.10.10.1)。

- U160 同時分享兩種:
  - RAM:Mooncake,45 GiB hugepages;
  - SSD:NVMe-oF 分享 `nvme0n1p3`。
- 114 跑 LMCache 0.5.4 MP server:
  - L1:114 的 RAM,24 GB,放在 hugepages;
  - L2:`mooncake_store`,RAM 模式用;或 `fs`(O_DIRECT,目錄是 NVMe-oF 掛上的分割區),SSD 模式用。
- vLLM 用 `LMCacheMPConnector`,GPU KV 341 格。
- 部署檔的正本在 repo 的 `deploy/lmcache/`(2026-11-30 收進來);114 上的副本在 `~/Workspace/daniel/rdmademo/`。
- 先前「不用 LMCache(#4701)」的顧慮：這次從 L2 讀回後回答都正確。

**實測(產品規格書 25.9 萬 tokens,每題清 GPU 與 L1,一次一個請求)**
- 暖機 181 s。
- TTFT 4.29 / 4.25 / 4.09 s。
- 每題從 U160 讀回 16.11 GiB,依據是 114 的 `irdma1` `ip4InOctets`。

一題 4.07 s 的時間拆解(每 0.1 s 取樣,`scripts/probes/ttft_timeline.py`):

| 時間 | 在做什麼 |
| --- | --- |
| 0 → 0.4 s | 查快取 |
| 0.4 → 1.8 s | RDMA 傳 16.11 GiB,11.6 GiB/s,100GbE 已跑滿 |
| 1.8 → 3.3 s | L1 搬進 GPU,16 GiB 約 1.5 s,約 11 GiB/s。卡在 GPU 的 PCIe:RTX 6000 Ada 支援 x16,在 114 只跑 Gen4 x8 |
| 3.3 → 4.07 s | prefill 沒命中的 669 tokens(259,389 − 330 格 × 784),再產生第一個字，約 0.7 s |

後兩段是 2026-11-27 在 SSD 模式量的(`scripts/probes/tail_probe.py` 加 vLLM `/metrics`),RAM 模式走的是同一段流程:
- **從 L2 讀回時:** queue 4.26 s,prefill 0.70 s。queue 包含等 LMCache prefetch 的 2.75 s(LMCache log `Prefetch request completed`),和等 KV 搬進 GPU 的時間。
- **同一題直接命中 GPU 時:** queue 2.79 s,prefill 0.67 s。兩者差 1.47 s,就是 L1 → GPU 的搬移。
- **LMCache log 的 `Retrieved 258720 tokens in 0.016 seconds`** 只是送出複製指令的時間，不是實際搬完。
- **tokenize 不是瓶頸:** 整份 prompt `/tokenize` 只要 0.32 s。
- **LMCache 是先把 L2 整批讀進 L1,再搬進 GPU,** 兩段沒有重疊。
- **命中 GPU 也會白讀一次:** 就算 GPU 已經有，LMCache 每次請求還是把 331 個 key 從 L2 讀進 L1,vLLM 也會等它讀完。網站每題都會先清 GPU,所以不影響展示的數字;但自己測「命中 GPU 多快」時會看到約 3.8 s,不是 0.3 s。

- 跟遠端 SSD 的 5.7 s 相比，只縮短了傳輸那段。
- Mooncake 暖機後用了 38.52 GB / 45 GB(483 個 key),問完三題後 39.67 GB。
- LMCache 每段都存一份 mamba 狀態，但讀取時只讀 attention 和最後一份狀態，所以存的量比讀的多一倍多。

**遇到的問題與解法**

| 問題 | 原因 | 解法 |
| --- | --- | --- |
| Mooncake handshake 失敗(RTR) | U160 多出 IPv6 link-local,IPv4 的 RoCE v2 GID 被擠到 index 2 | U160 `nmcli con mod "Wired connection 1" ipv6.method ignore`<br>兩端都用 `gid-entry.sh` 自動找 GID,不寫死 `MC_GID_INDEX` |
| L1 24 GB 註冊記憶體失敗(Cannot allocate memory) | irdma 用 4 KB 頁註冊有上限：12 GB 可以,16 GB 失敗;2 MB 頁 32 GB 可以 | L1 用 hugepages:LMCache patch 加 `LMCACHE_L1_HUGEPAGES=1`,並設 `--no-l1-use-lazy --shm-name ""` |
| vLLM `register_kv_caches` 等 300 s 逾時 | LMCache 的 GPU 暫存 buffer 預設 4 批，約 784 MiB,GPU 只剩 688 MiB | LMCache patch,`LMCACHE_GPU_TEMP_BATCH=1`(約 196 MiB) |
| TTFT 60–140 s,每題只命中前約 4 成 | **vLLM 0.28 的 bug。** 同時有 `--mamba-cache-mode align`、async scheduling(預設開)、每段 prefill 跨超過 1 格(預設 1568 tokens = 2 格)時,`MambaManager` 每段每個 mamba 群組漏 1 格。<br>長文件算到一半 GPU KV 就滿，請求被 preempt 52 次，每次都打斷寫入 L2 | vLLM 加 `--no-async-scheduling`。之後 0 次 preempt,KV 使用率線性爬到約 97%。<br>參考 [1CatAI/1Cat-vLLM PR #956](https://github.com/1CatAI/1Cat-vLLM/pull/956) |
| Mooncake 回 -705(key 已存在)造成寫入失敗 | 是 preempt 後重送同一段的連帶現象，不是根本原因 | LMCache patch 把 -705 視為成功，留著無害 |
| 每題可能從 114 的 RAM(L1)回答 | `reset_prefix_cache` 清不到 LMCache 的 L1 | 網站加 `lanes[].lmcache_url`,每題清完 GPU 再 `POST /cache/clear` |

- 先前在 GPU KV 校準時量到「LMCache 要約 2.2 倍 prompt 的 KV 才不會 preempt」,應該也是同一個 bug,不是 LMCache 需要額外空間。
- 用 `scripts/probes/preempt_probe.py` 量 `/metrics` 的 `vllm:kv_cache_usage_perc` 就看得出來：有 bug 時，使用率爬到 100% 後歸零，再從更高處重爬。

**測試注意**
- 自己送請求驗證命中時，請求參數要跟網站一致，特別是 `chat_template_kwargs.enable_thinking: false`。少了它，token 從第 3 個就不同，完全不命中，還會多寫 17 GB 進 Mooncake,把正式的快取擠掉。
- 比對前綴可以用 vLLM 的 `/tokenize`,不會碰到快取。
- 從乾淨狀態重測的步驟:
  1. 在 U160 的 `~/workspace/daniel/kvcachedemo` 跑 `docker compose --env-file config.env restart`,把 Mooncake 清空;
  2. 在 114 跑 `docker compose --env-file config.env -f compose-ram.yaml up -d --force-recreate`;
  3. 等 `/v1/models` 回應，約 170 s。

## 遠端 SSD(LMCache MP + NVMe-oF over RDMA)實測,2026-11-27

架構同上一節，只把 L2 換成 fs:114 用 `nvme-rdma` 連上 U160 的 `nvme0n1p3`(M.2 4IG2-P,PCIe Gen4 x4),掛在 `~/kv-ssd`,L2 目錄 `~/kv-ssd/lmcache`。`install.sh ssd` 裝好後由開機服務 `kvcache-llm.service` 啟動，每次啟動先清空 L2。

**實測(同一份文件、同樣三題，每題清 GPU 與 L1)**

| L2 設定 | TTFT | 讀 16.11 GiB 花多久 |
| --- | --- | --- |
| `{"type":"fs","use_odirect":true}` | 7.89 / 8.20 / 7.15 s | 約 4.9 s,3.3 GiB/s |
| `{"type":"fs_native","use_odirect":true,"num_workers":16}` | 5.71 / 5.62 / 5.46 s | 約 2.7 s,約 6 GiB/s |

- 暖機 181 s,0 次 preempt。三題回答都正確。
- 遠端碟上用了 40 GB,一共 498 個檔:
  - 331 個 attention 檔，每個 49 MiB;
  - 166 個 mamba 狀態檔，每個 147 MiB。

  問完三題後還是 40 GB。
- **`fs` 慢的原因:** 一批 key 一個檔讀完才讀下一個(`fs_l2_adapter.py` 的 `_execute_load` 逐一 `await`),等於只有一個讀取在排隊。`fs_native` 用 C++ worker 多執行緒讀。
- **碟和網路的上限:** 在 114 用 `dd iflag=direct bs=4M` 讀 L2 上的 331 個 attention 檔，一次讀 1 / 4 / 16 個檔時，分別是 1.31 / 4.78 / 5.87 GiB/s。`fs_native` 已經接近這個上限，再往上就卡在這顆碟，不是 100GbE。
- 時間拆解：查快取約 0.4 s,讀取約 2.75 s,L1 → GPU 約 1.5 s,prefill 和第一個字約 0.7 s。後兩段和 RAM 模式相同(見上一節)。
- `fs_native` 另有 `max_capacity_gb`(容量上限，用來淘汰)。目前沒設，因為每天開機會清空。

## 本機 RAM(72,LMCache L1 only)對遠端 RAM(114),2026-11-30

- 72(APEX-X100-A01,帳號 innodisk)跑 `llm-server` 的 `ram-local` 模式:
  - LMCache 只有 L1,48 GiB,沒有 L2;網站的 local lane 不設 `lmcache_url`,每題只清 GPU。
  - 映像 `lmcache-local:v0.28.0` = 官方 `vllm/vllm-openai:v0.28.0`(內建 LMCache 0.5.4)+ `patch_gpu_temp_batch.py`,不含 Mooncake。
- 同時問三題(網站流程，暖機 171 s):

| | TTFT | 回答 |
| --- | --- | --- |
| 遠端 RAM(114 ← U160 Mooncake) | 4.27 / 4.17 / 4.05 s | 正確，每題讀 16.11 GiB |
| 本機 RAM(72) | 2.59 / 2.63 / 2.49 s | 正確，兩邊一字不差 |

- 差距不只是網路：72 的 GPU 跑 PCIe x16,114 只跑 x8,所以 L1 → GPU 那段 72 也比較快。72 的時間拆解沒有量。
- **114 的 L1 降到 22 GiB:** 2026-11-30 114 RAM 模式起不來，LMCache 回 `cudaHostRegister failed: invalid argument`。
  - 在容器裡實測：用 hugepages 時 22、23 GiB 可以登記,24 GiB 不行;用 4 KB 頁 24 GiB 可以。
  - 11/27 同樣是 24 GiB 卻可以。刪掉 `/dev/shm` 一個 24 GB 的殘留檔之後還是不行，原因沒查。
  - 一題最多放約 16.3 GiB,所以 22 GiB 夠用。
- 114 的 `/dev/shm` 殘留過 `vllm_offload_*.mmap`(舊的 OffloadingConnector vLLM,24 GB)。`llm-server` 的 `_start.sh` 現在每次啟動都會刪掉沒有程序在用的這類檔案。

**待辦**
- 114 的 GPU 只跑 PCIe x8。換到 x16 插槽的話,L1 → GPU 理論上約 0.75 s,兩種模式都可以少約 0.7 s。主機板有沒有可用的 x16 插槽，還沒確認。
- `num_workers` 只試了 16。
- Mooncake 滿了之後的淘汰行為還沒觀察。
