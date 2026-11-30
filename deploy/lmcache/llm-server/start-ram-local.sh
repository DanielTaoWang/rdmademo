#!/usr/bin/env bash
# 本機 RAM 模式(KV 存在本機 RAM 的 L1,不需要 cache server)
exec "$(dirname "$0")/_start.sh" ram-local "$@"
