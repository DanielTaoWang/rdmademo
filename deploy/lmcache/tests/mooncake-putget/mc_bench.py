#!/usr/bin/env python3
"""Mooncake 直接 put / get 測試(不經 vLLM / LMCache)。

本機只當 client(global_segment_size=0,不提供記憶體),資料存在對端 mooncake_client 提供的記憶體。
使用 register_buffer + put_from / get_into(零複製介面:網卡直接讀寫已登記的本機緩衝區)。

量測:
  put       : 循序寫入 N 個物件
  get_seq   : 單一執行緒、一次一個物件循序讀回(對應「單一資料流」)
  get_batch : batch_get_into 一次讀回所有物件(由 Mooncake 內部並行)

用法:
  MC_GID_INDEX=1 python mc_bench.py [物件大小 MiB=64] [物件數=64] [重複=3]
"""
import mmap, os, sys, time
from mooncake.store import MooncakeDistributedStore

OBJ_MIB = int(sys.argv[1]) if len(sys.argv) > 1 else 64
N = int(sys.argv[2]) if len(sys.argv) > 2 else 64
REPEAT = int(sys.argv[3]) if len(sys.argv) > 3 else 3
OBJ = OBJ_MIB << 20
TOTAL = OBJ * N
assert TOTAL <= 12 << 30, "本機登記的緩衝區須低於 16 GB(irdma 4 KB 頁登記上限)"

store = MooncakeDistributedStore()
rc = store.setup(
    os.environ.get("LOCAL_IP", "10.10.10.2"),                        # local_hostname(RDMA 網段)
    f"http://{os.environ.get('CACHE_IP', '10.10.10.1')}:8090/metadata",     # metadata_server(對端 master 內建)
    0,                                      # global_segment_size:本機不提供記憶體
    512 << 20,                              # local_buffer_size
    "rdma",                                 # protocol
    os.environ.get("RDMA_DEV", "irdma1"),                         # rdma_devices
    f"{os.environ.get('CACHE_IP', '10.10.10.1')}:50051",                  # master_server_addr
)
print(f"setup rc={rc}", flush=True)
if rc != 0:
    sys.exit(1)

buf = mmap.mmap(-1, TOTAL, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
import ctypes
base = ctypes.addressof(ctypes.c_char.from_buffer(buf))
for off in range(0, TOTAL, 4096):          # 先觸碰每一頁,避免量到缺頁時間
    buf[off] = (off // OBJ) & 0xFF
rc = store.register_buffer(base, TOTAL)
print(f"register_buffer {TOTAL/2**30:.1f} GiB rc={rc}", flush=True)
if rc != 0:
    sys.exit(1)

keys = [f"mcbench_{i}" for i in range(N)]
ptrs = [base + i * OBJ for i in range(N)]
sizes = [OBJ] * N
gib = TOTAL / 2**30

def show(name, dt, bad):
    print(f"{name:10s} {gib:6.2f} GiB  {dt*1000:9.1f} ms  {gib/dt:6.2f} GiB/s  ({TOTAL/dt/1e9:6.2f} GB/s)  失敗={bad}", flush=True)

for r in range(REPEAT):
    for k in keys:
        store.remove(k, True)
    t = time.perf_counter()
    bad = sum(store.put_from(k, p, OBJ) != 0 for k, p in zip(keys, ptrs))
    show(f"r{r} put", time.perf_counter() - t, bad)

    t = time.perf_counter()
    bad = sum(store.get_into(k, p, OBJ) != OBJ for k, p in zip(keys, ptrs))
    show(f"r{r} get_seq", time.perf_counter() - t, bad)

    t = time.perf_counter()
    res = store.batch_get_into(keys, ptrs, sizes)
    show(f"r{r} get_bat", time.perf_counter() - t, sum(x != OBJ for x in res))

ok = all(buf[i * OBJ] == (i * OBJ // OBJ) & 0xFF for i in range(N))
print(f"內容檢查:{'正確' if ok else '錯誤'}", flush=True)
for k in keys:
    store.remove(k, True)
store.unregister_buffer(base)
store.close()
