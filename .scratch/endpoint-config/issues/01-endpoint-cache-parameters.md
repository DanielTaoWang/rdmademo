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
