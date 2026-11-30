"""讓 LMCache MP 模式的 L1(CPU pinned DRAM)可用 2 MB hugepages 配置,由環境變數 LMCACHE_L1_HUGEPAGES=1 開啟。

原因:Mooncake L2 adapter 要把整塊 L1 預先登記給網卡(preregister_l1_memory)。114 的 irdma 網卡以 4 KB 頁
登記超過 12 GB 就失敗(Cannot allocate memory),2 MB 頁 32 GB 也成功(tests/reg-limit)。
LMCache 的 MixedMemoryAllocator 本來就支援 use_hugepages(mmap MAP_HUGETLB + cudaHostRegister),
只是 MP 模式建立 L1 時沒有傳這個參數。需要主機預留 hugepages(vm.nr_hugepages)。
"""
from pathlib import Path

import lmcache.v1.distributed.memory_manager.l1_memory_manager as m

p = Path(m.__file__)
t = p.read_text()
old = """        return MixedMemoryAllocator(
            config.size_in_bytes,
            align_bytes=config.align_bytes,
        )
"""
new = """        # rdmademo patch: LMCACHE_L1_HUGEPAGES=1 -> 2 MB hugepages (see /opt/patch_l1_hugepages.py)
        import os as _os

        return MixedMemoryAllocator(
            config.size_in_bytes,
            align_bytes=config.align_bytes,
            use_hugepages=_os.environ.get("LMCACHE_L1_HUGEPAGES") == "1",
        )
"""
assert t.count(old) == 1, "LMCache 版本不同,找不到要改的 MixedMemoryAllocator 呼叫"
p.write_text(t.replace(old, new))
print("patched", p)
