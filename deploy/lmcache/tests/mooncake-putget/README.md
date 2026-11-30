# Mooncake put / get 測試(114 → U160,不經 vLLM / LMCache)

程式:`mc_bench.py`(由 sdd2-rdmakvcachebenchmark/environment_test/17 複製,改成新機器的位址)。
U160:`kvcache-share` 服務起的 mooncake-master + store(45 GiB hugepages,QP 3)。

```bash
docker run --rm --network host --ipc host --device /dev/infiniband --ulimit memlock=-1 --cap-add IPC_LOCK \
  -e MC_NUM_QP_PER_EP=3 -e MC_TCP_BIND_ADDRESS=10.10.10.2 -v "$PWD:/w" --entrypoint bash mooncake-irdma:0.3.13.post1 \
  /w/gid-entry.sh irdma1 10.10.10.2 bash -c "cd /w && python3 mc_bench.py 64 64 3"
```

## 2026-11-26 run1.log:失敗

1,728 次 `Handshake rejected ... Failed to modify QP to RTR`。U160 的 GID 第 1 格是多出來的 IPv6 link-local
(`ipv6.method=auto`),IPv4 被擠到第 2 格,兩端都用 GID_INDEX=1 → 一邊 IPv6、一邊 IPv4。
修正:U160 `nmcli con mod "Wired connection 1" ipv6.method ignore` + 重開機;兩端 compose 改用 `gid-entry.sh` 啟動時自動找格號。

## 2026-11-26 run2.log:成功(64 個 64 MiB 物件,共 4 GiB,3 輪,失敗 0,內容正確)

| 操作 | 本次(QP 3) | 舊機器 10-21(QP 2) |
|---|---|---|
| put | 7.05~7.26 GB/s | 8.50~8.61 GB/s |
| get_seq(一次讀一個) | **10.42~10.55 GB/s** | 8.80~8.93 GB/s |
| get_bat(batch_get_into) | **12.11~12.13 GB/s**(約 100GbE 上限) | 9.31~9.32 GB/s |

唯一錯誤為非致命的 `fork compatibility: Invalid argument`(舊機器同樣有)。
