# 推論端點的快取參數配置

Status: needs-triage

## 問題

demo 是否成立,取決於兩個推論端點的快取設定。這不屬於 demo 網站的範圍,但要另外討論並定案。

- **無快取欄**:vLLM 預設開啟 automatic prefix caching,算過的 KV 會留在 GPU。多輪對話的第 2 輪起,或同一份文件被再次提問時,會直接命中 GPU prefix cache,TTFT 從約 6 s 降到約 0.1 s,兩欄就看不出差異。候選做法:`--no-enable-prefix-caching`。
- **有快取欄**:如果 GPU prefix cache 夠大,文件會直接從 GPU 命中,觀眾看到的是 GPU 的速度,不是 RDMA 遠端快取的速度。

## 目前構想

使用者的構想是**模擬 GPU 不足的情況**,類似評測報告中「GPU KV 容量校準」的做法(`--kv-cache-memory-bytes`)。

## 待討論

- 無快取欄要關閉 prefix cache,還是同樣用縮小 GPU KV 的方式?
- 有快取欄的 GPU KV 容量要怎麼校準?demo 現場無法控制提問順序,也有多輪對話,這和評測時的 tile 順序不同。
- 定案後寫入 README 的「端點需求」。
