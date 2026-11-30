# 本機模式(compose-ram-local / compose-ssd-local)用的 LMCache:官方 vLLM v0.28.0 映像內建的 LMCache 0.5.4,
# 只加 GPU 暫存區批次(patch_gpu_temp_batch.py)。不含 Mooncake / irdma,不需要網路。
# 建置:docker build -t lmcache-local:v0.28.0 images/lmcache-local
FROM vllm/vllm-openai:v0.28.0
# GPU 暫存區批次可調(LMCACHE_GPU_TEMP_BATCH,預設 4):KV 開到 341 格時 GPU 放不下 4 × 196 MiB
COPY patch_gpu_temp_batch.py /opt/patch_gpu_temp_batch.py
RUN python3 /opt/patch_gpu_temp_batch.py
