#!/usr/bin/env bash
# 在 LLM server(本機)建兩個映像,並把 cache server 要用的傳過去。
#   mooncake-irdma:0.3.13.post1       Mooncake v0.3.13.post1 + irdma patch(兩台都用;cache server 跑 master/store)
#   lmcache-mooncake-irdma:v0.28.0    vLLM v0.28.0 + 上面的 Mooncake + LMCache 0.5.4 lmcache_mooncake 擴充(LLM server RAM 模式)
# 用法:./build-images.sh            只建映像
#       ./build-images.sh --push     建完再傳到 cache server 並 docker load
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
CACHE_SERVER=${CACHE_SERVER:-apex-p300@10.10.10.1}

docker image inspect mooncake-irdma:0.3.13.post1 >/dev/null 2>&1 \
  || docker build -t mooncake-irdma:0.3.13.post1 "$HERE/images/mooncake-irdma"
docker image inspect lmcache-mooncake-irdma:v0.28.0 >/dev/null 2>&1 \
  || docker build -t lmcache-mooncake-irdma:v0.28.0 "$HERE/images/lmcache-mooncake"

if [ "${1:-}" = --push ]; then
  echo "傳送 mooncake-irdma:0.3.13.post1 到 $CACHE_SERVER ..."
  docker save mooncake-irdma:0.3.13.post1 | gzip -1 | ssh "$CACHE_SERVER" 'gunzip | docker load'
fi
docker images --format '{{.Repository}}:{{.Tag}}\t{{.Size}}' | grep -E 'mooncake-irdma|lmcache-mooncake-irdma'
