#!/usr/bin/env bash
# 容器 entrypoint 前置:找出 RDMA 裝置上對應這個 IPv4 的 RoCE v2 GID 格號,設成 MC_GID_INDEX 再執行後面的指令。
# 不寫死 GID_INDEX:網卡多了 IPv6 位址時,IPv4 的格號會被擠到後面(U160 曾因此 1 → 2,連線全部失敗)。
# 用法:gid-entry.sh <RDMA 裝置> <RDMA IPv4> <指令...>
set -euo pipefail
dev=$1 ip=$2; shift 2
ports=/sys/class/infiniband/$dev/ports/1
want=$(printf '0000:0000:0000:0000:0000:ffff:%02x%02x:%02x%02x' ${ip//./ })

find_gid() {
  local g i
  for g in "$ports"/gids/*; do
    i=${g##*/}
    [ "$(cat "$g")" = "$want" ] || continue
    [ "$(cat "$ports/gid_attrs/types/$i" 2>/dev/null)" = "RoCE v2" ] && { echo "$i"; return 0; }
  done
  return 1
}

# 網卡的 IP 可能比容器晚起來:找不到就等
until idx=$(find_gid); do
  echo "[gid-entry] $dev 上還沒有 $ip 的 RoCE v2 GID,5 秒後再找"
  sleep 5
done
echo "[gid-entry] $dev $ip → MC_GID_INDEX=$idx"
export MC_GID_INDEX=$idx
exec "$@"
