"""114 irdma 網卡的記憶體登記上限:以 Mooncake register_buffer 登記不同大小的記憶體,比較 4 KB 頁與 2 MB 透明大頁(madvise)。

用法:python3 reg_limit.py 4k|thp <GB> [<GB> ...]
由 sdd2-rdmakvcachebenchmark/cache_test/04_s5_smoke/reg_limit.py 改寫:新機器位址、可選 THP。
"""
import ctypes, mmap, os, sys
from mooncake.store import MooncakeDistributedStore

mode = sys.argv[1]
cache = os.environ.get("CACHE_IP", "10.10.10.1")
s = MooncakeDistributedStore()
assert s.setup(os.environ.get("LOCAL_IP", "10.10.10.2"), f"http://{cache}:8090/metadata", 0, 64 << 20,
               "rdma", os.environ.get("RDMA_DEV", "irdma1"), f"{cache}:50051") == 0


def huge_kb():
    for line in open("/proc/meminfo"):
        if line.startswith("AnonHugePages:"):
            return int(line.split()[1])
    return 0


for gb in map(int, sys.argv[2:]):
    n = gb << 30
    m = mmap.mmap(-1, n, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
    if mode == "thp":
        m.madvise(mmap.MADV_HUGEPAGE)
    before = huge_kb()
    for off in range(0, n, 4096):
        m[off] = 1
    thp_gib = (huge_kb() - before) / 2**20
    p = ctypes.addressof(ctypes.c_char.from_buffer(m))
    rc = s.register_buffer(p, n)
    print(f"RESULT {mode} {gb:3d} GB rc={rc}  (其中 THP {thp_gib:.1f} GiB)", flush=True)
    if rc == 0:
        s.unregister_buffer(p)
    del p
    m.close()
s.close()
