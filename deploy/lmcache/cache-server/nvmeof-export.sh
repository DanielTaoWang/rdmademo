#!/usr/bin/env bash
# 把 NVME_DEVICE 以 NVMe-oF over RDMA 匯出,只允許 NVME_HOST_NQN 連線。可重複執行(已匯出就略過)。
# 用法:sudo ./nvmeof-export.sh [start|stop|status]     設定在 config.env
# 做法同 sdd2-rdmakvcachebenchmark/environment_test/08_nvmeof-export 與 nvmeof-panel 的 share_helper。
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
set -a; . "$HERE/config.env"; set +a

CFG=/sys/kernel/config/nvmet
SUB=$CFG/subsystems/$NVME_NQN
HOST=$CFG/hosts/$NVME_HOST_NQN
PORT=$CFG/ports/1
log() { echo "[nvmeof-export] $*"; }

start() {
  if [ ! -b "$NVME_DEVICE" ]; then
    log "找不到 $NVME_DEVICE,略過 SSD 分享(RAM 分享不受影響)"; return 0
  fi
  # 安全檢查:匯出期間對端不可掛載,否則兩邊同時寫會毀損檔案系統
  local dev; dev=$(readlink -f "$NVME_DEVICE")
  if findmnt -rno SOURCE | grep -qx "$dev"; then log "拒絕:$dev 已掛載"; exit 1; fi
  # lsblk 會列出裝置本身與所有子分割區,所以誤填整顆系統碟(nvme0n1)也會在這裡被擋下
  if lsblk -nro MOUNTPOINTS "$dev" | grep -q .; then log "拒絕:$dev 或其子分割區已掛載"; exit 1; fi
  if grep -vE '^\s*#' /etc/fstab | grep -qE "(^|\s)($dev|$NVME_DEVICE)(\s|$)"; then log "拒絕:$dev 在 /etc/fstab"; exit 1; fi

  modprobe nvmet nvmet-rdma
  mountpoint -q /sys/kernel/config || mount -t configfs none /sys/kernel/config

  [ -d "$SUB" ] || mkdir "$SUB"
  echo 0 > "$SUB/attr_allow_any_host"
  [ -d "$HOST" ] || mkdir "$HOST"
  [ -e "$SUB/allowed_hosts/$NVME_HOST_NQN" ] || ln -s "$HOST" "$SUB/allowed_hosts/$NVME_HOST_NQN"

  [ -d "$SUB/namespaces/1" ] || mkdir "$SUB/namespaces/1"
  if [ "$(cat "$SUB/namespaces/1/enable")" != 1 ]; then
    echo -n "$dev" > "$SUB/namespaces/1/device_path"     # 寫解析後的實際路徑(例如 /dev/nvme0n1p3)
    echo 1 > "$SUB/namespaces/1/enable"
  fi

  if [ ! -d "$PORT" ]; then
    mkdir "$PORT"
    echo "$RDMA_IP"   > "$PORT/addr_traddr"
    echo rdma         > "$PORT/addr_trtype"
    echo "$NVME_PORT" > "$PORT/addr_trsvcid"
    echo ipv4         > "$PORT/addr_adrfam"
  fi
  [ -e "$PORT/subsystems/$NVME_NQN" ] || ln -s "$SUB" "$PORT/subsystems/$NVME_NQN"
  log "已匯出 $NVME_DEVICE → $NVME_NQN @ $RDMA_IP:$NVME_PORT(只允許 $NVME_HOST_NQN)"
}

stop() {  # 收回(反向順序);LLM server 要先 nvme disconnect
  [ -e "$PORT/subsystems/$NVME_NQN" ] && rm "$PORT/subsystems/$NVME_NQN"
  [ -d "$PORT" ] && [ -z "$(ls "$PORT/subsystems")" ] && rmdir "$PORT"
  if [ -d "$SUB" ]; then
    [ -d "$SUB/namespaces/1" ] && { echo 0 > "$SUB/namespaces/1/enable"; rmdir "$SUB/namespaces/1"; }
    [ -e "$SUB/allowed_hosts/$NVME_HOST_NQN" ] && rm "$SUB/allowed_hosts/$NVME_HOST_NQN"
    rmdir "$SUB"
  fi
  [ -d "$HOST" ] && rmdir "$HOST" || true
  log "已收回 $NVME_NQN"
}

status() {
  if [ -d "$SUB" ]; then
    echo "subsystem: $NVME_NQN"
    echo "device:    $(cat "$SUB/namespaces/1/device_path" 2>/dev/null)  enable=$(cat "$SUB/namespaces/1/enable" 2>/dev/null)"
    echo "port:      $(cat "$PORT/addr_trtype" 2>/dev/null) $(cat "$PORT/addr_traddr" 2>/dev/null):$(cat "$PORT/addr_trsvcid" 2>/dev/null)"
    echo "allowed:   $(ls "$SUB/allowed_hosts" 2>/dev/null)"
  else
    echo "未匯出"
  fi
}

case "${1:-start}" in start) start ;; stop) stop ;; status) status ;; *) echo "用法:$0 [start|stop|status]"; exit 2 ;; esac
