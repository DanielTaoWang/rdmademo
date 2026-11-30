#!/usr/bin/env bash
# 本機 SSD 模式(KV 存在 config.env 的 LOCAL_SSD_DIR,不需要 cache server)。每次啟動先清空
exec "$(dirname "$0")/_start.sh" ssd-local "$@"
