"""讓 LMCache 的 GPU 暫存區批次大小可由環境變數 LMCACHE_GPU_TEMP_BATCH 設定(預設維持官方的 4)。

原因:登記 KV 時 GPUCacheContext 會配一塊 GPU 暫存區 = 單一 chunk(784 tokens × 全部層,約 196 MiB)× 4,
共 784 MiB。vLLM 的 KV 開到 341 格後 GPU 只剩約 688 MiB,配不下 → register_kv_caches 失敗、vLLM 300 秒後退出。
設成 1 只配 196 MiB;搬移程式依 cache_context.max_batch_size 分批,一次搬 1 個 chunk。
"""
from pathlib import Path

import lmcache.v1.platform.cuda.cache_context as m

p = Path(m.__file__)
t = p.read_text()
old = """        self._temp_buffer = _TempGPUBuffer(
            kv_layer_groups_manager=self.kv_layer_groups_manager_,
            lmcache_tokens_per_chunk=lmcache_tokens_per_chunk,
            device=self.device_,
            max_batch_size=4,
        )
"""
new = """        # rdmademo patch: LMCACHE_GPU_TEMP_BATCH (default 4) -> GPU temp buffer chunks (see /opt/patch_gpu_temp_batch.py)
        import os as _os

        self._temp_buffer = _TempGPUBuffer(
            kv_layer_groups_manager=self.kv_layer_groups_manager_,
            lmcache_tokens_per_chunk=lmcache_tokens_per_chunk,
            device=self.device_,
            max_batch_size=int(_os.environ.get("LMCACHE_GPU_TEMP_BATCH", "4")),
        )
"""
assert t.count(old) == 1, "LMCache 版本不同,找不到要改的 _TempGPUBuffer 呼叫"
p.write_text(t.replace(old, new))
print("patched", p)
