#!/usr/bin/env bash
# RAM 模式(cache server 的 RAM,Mooncake over RDMA)
exec "$(dirname "$0")/_start.sh" ram "$@"
