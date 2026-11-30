# 乾淨、獨立的 Mooncake(不含 vLLM / CUDA),從原始碼編譯並打上 irdma patch
# 版本 v0.3.13.post1;兩端(本機測試、對端 master/store)使用同一個 image
# patch 修正 irdma 在 QP RESET -> INIT 時回傳 EINVAL 的問題(見 irdma_patch_v0.3.13.post1.diff 內註解)
# 建置:docker build -t mooncake-irdma:0.3.13.post1 images/mooncake-irdma(或 ./build-images.sh)
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      git ca-certificates wget curl sudo build-essential cmake ninja-build pkg-config \
      python3 python3-dev python3-pip libibverbs-dev ibverbs-providers rdma-core libnuma-dev \
 && rm -rf /var/lib/apt/lists/*

RUN git clone --branch v0.3.13.post1 --recurse-submodules --shallow-submodules \
      https://github.com/kvcache-ai/Mooncake.git /opt/mooncake
COPY irdma_patch_v0.3.13.post1.diff /opt/
RUN cd /opt/mooncake && git apply /opt/irdma_patch_v0.3.13.post1.diff && git diff --stat

WORKDIR /opt/mooncake
RUN bash dependencies.sh -y

RUN mkdir -p build && cd build && \
    cmake .. -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=ON \
      -DWITH_TE=ON -DWITH_STORE=ON -DUSE_CUDA=OFF -DUSE_NOF=OFF -DWITH_EP=OFF \
      -DWITH_P2P_STORE=OFF -DWITH_STORE_GO=OFF -DWITH_STORE_RUST=OFF -DBUILD_UNIT_TESTS=OFF \
 && ninja && ninja install && ldconfig

# 確認執行檔與 patch
RUN which mooncake_master mooncake_client || find /opt/mooncake/build -name 'mooncake_master' -o -name 'mooncake_client' -o -name 'transfer_engine_bench' -o -name 'store*.so' | head
RUN grep -c "max_qp_rd_atom_" /opt/mooncake/mooncake-transfer-engine/src/transport/rdma_transport/rdma_context.cpp
WORKDIR /
