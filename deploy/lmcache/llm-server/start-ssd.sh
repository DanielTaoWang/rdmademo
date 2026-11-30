#!/usr/bin/env bash
# SSD 模式(cache server 的 SSD,NVMe-oF over RDMA)。遠端分割區要先手動格式化過
exec "$(dirname "$0")/_start.sh" ssd "$@"
