# vLLM v0.28.0 + 打過 irdma patch 的 Mooncake v0.3.13.post1 + LMCache 0.5.4 的 lmcache_mooncake 擴充
# Mooncake 函式庫直接取自 mooncake-irdma:0.3.13.post1(同為 Ubuntu 24.04 / glibc 2.39)
# 只新增 lmcache_mooncake 擴充,以及 L1 hugepages 開關(patch_l1_hugepages.py)、GPU 暫存區批次(patch_gpu_temp_batch.py)、key 已存在視為成功(patch_mooncake_exists.py),LMCache 其餘部分維持官方原樣
# 建置:docker build -t lmcache-mooncake-irdma:v0.28.0 images/lmcache-mooncake(需先有 mooncake-irdma;或 ./build-images.sh)
FROM mooncake-irdma:0.3.13.post1 AS mc

FROM vllm/vllm-openai:v0.28.0
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      git build-essential libibverbs-dev ibverbs-providers rdma-core libnuma-dev \
      libgoogle-glog-dev libgflags-dev libjsoncpp-dev libunwind-dev libyaml-cpp-dev \
      libcurl4-openssl-dev liburing-dev libzstd-dev libasio-dev libxxhash-dev libboost-dev libmsgpack-dev \
 && rm -rf /var/lib/apt/lists/*

COPY --from=mc /opt/mooncake /opt/mooncake
COPY --from=mc /usr/local/lib/libasio.so /usr/local/lib/libmooncake_common.so \
               /usr/local/lib/libmooncake_store.so /usr/local/lib/libtransfer_engine.so /usr/local/lib/
RUN ldconfig && ldd /usr/local/lib/libmooncake_store.so | grep "not found" && exit 1 || echo "mooncake libs OK"

RUN git clone --depth 1 --branch v0.5.4 https://github.com/LMCache/LMCache /opt/lmcache-src
# key 已存在(-705)視為寫入成功:原本整批算失敗、無限重送,卡住後面的寫入
COPY patch_mooncake_exists.py /opt/patch_mooncake_exists.py
RUN python3 /opt/patch_mooncake_exists.py
COPY build_ext.py /opt/build_ext.py
RUN python3 /opt/build_ext.py

# L1 可用 2 MB hugepages(LMCACHE_L1_HUGEPAGES=1):4 KB 頁登記給 irdma 網卡超過 12 GB 會失敗
COPY patch_l1_hugepages.py /opt/patch_l1_hugepages.py
RUN python3 /opt/patch_l1_hugepages.py
# GPU 暫存區批次可調(LMCACHE_GPU_TEMP_BATCH,預設 4):KV 開到 341 格時 GPU 放不下 4 × 196 MiB
COPY patch_gpu_temp_batch.py /opt/patch_gpu_temp_batch.py
RUN python3 /opt/patch_gpu_temp_batch.py

WORKDIR /
RUN python3 -c "import lmcache.lmcache_mooncake as m; print('extension OK:', m.__file__)" \
 && python3 -c "import lmcache.v1.distributed.l2_adapters.mooncake_store_l2_adapter; print('adapter OK')" \
 && ldd $(python3 -c "import lmcache.lmcache_mooncake as m; print(m.__file__)") | grep -E "mooncake_store|transfer_engine"
