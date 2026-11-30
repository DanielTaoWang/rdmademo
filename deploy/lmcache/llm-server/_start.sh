#!/usr/bin/env bash
# LLM server 一鍵啟動。start-ssd.sh / start-ram.sh / stop.sh / 開機服務都呼叫這支。
#   ./_start.sh ssd              SSD 模式:等 cache server → NVMe-oF 連線 + 掛載 → 清空 L2 → 起 compose-ssd.yaml
#                                (遠端分割區要先手動格式化過)
#   ./_start.sh ram              RAM 模式:等 cache server 的 Mooncake master → 起 compose-ram.yaml
#   ./_start.sh ssd-local        本機 SSD 模式:清空 LOCAL_SSD_DIR → 起 compose-ssd-local.yaml(不需要 cache server)
#   ./_start.sh ram-local        本機 RAM 模式:KV 只放 L1(本機 RAM)→ 起 compose-ram-local.yaml(不需要 cache server)
#   ./_start.sh boot            開機服務用:依 config.env 的 MODE(install.sh 設定)啟動,不等 vLLM 就緒
#   ./_start.sh stop             停容器、卸載、斷線
# 對面還沒開機時每 5 秒重試,不設上限,所以兩台的開機順序不拘。需要 root(不是的話自動 sudo)。
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"
export PATH="$PATH:/snap/bin"            # snap 版 docker;systemd 的 PATH 沒有 /snap/bin
set -a; . "$HERE/config.env"; set +a
OWNER_DIR=$(cd "$HERE/../.." && pwd)   # ~/Workspace/daniel
OWNER=$(stat -c %U "$HERE")
MARKER=.remote-kv-ssd                   # 只寫在遠端分割區上;容器看不到就不啟動(見 compose-ssd.yaml)

USAGE="用法:$0 ssd | ram | ssd-local | ram-local | boot | stop"
CMD=${1:?$USAGE}; shift
WAIT=1
if [ "$CMD" = boot ]; then CMD=$MODE; WAIT=0; fi
log() { echo "[$(date +%T)] $*"; }

# 一直重試到成功;每 30 秒印一次還在等什麼
retry() {
  local what=$1; shift; local n=0
  until "$@"; do
    [ $((n % 6)) = 0 ] && log "等待 $what ..."
    n=$((n + 1)); sleep 5
  done
}

# 依 subsystem NQN 找本機裝置(nvme1n1 這類名稱會變)
find_dev() {
  local ns
  for ns in /sys/class/nvme-subsystem/*/nvme*n*; do
    [ -e "$ns" ] && [ "$(cat "$(dirname "$ns")/subsysnqn")" = "$NVME_NQN" ] && { echo "/dev/$(basename "$ns")"; return 0; }
  done
  for ns in /sys/class/nvme/nvme*/nvme*n*; do
    [ -e "$ns" ] && [ "$(cat "$(dirname "$ns")/subsysnqn")" = "$NVME_NQN" ] && { echo "/dev/$(basename "$ns")"; return 0; }
  done
  return 1
}
nvme_connect() {
  find_dev >/dev/null && return 0
  # ctrl-loss-tmo -1:cache server 中途重開機時,kernel 一直重連(預設 10 分鐘後放棄並移除裝置)
  nvme connect -t rdma -a "$CACHE_SERVER_IP" -s "$NVME_PORT" -n "$NVME_NQN" --hostnqn "$NVME_HOST_NQN" \
    --ctrl-loss-tmo=-1 --reconnect-delay=5 >/dev/null 2>&1 || return 1
  for _ in $(seq 20); do find_dev >/dev/null && return 0; sleep 0.5; done
  return 1
}
ping_cache_server() { ping -c1 -W1 "$CACHE_SERVER_IP" >/dev/null 2>&1; }
mooncake_up() { timeout 3 bash -c ">/dev/tcp/$CACHE_SERVER_IP/$MC_MASTER_PORT" 2>/dev/null; }

stop_all() {
  for f in compose-ssd.yaml compose-ram.yaml compose-ssd-local.yaml compose-ram-local.yaml; do
    docker compose --env-file "$HERE/config.env" -f "$HERE/$f" down 2>/dev/null || true
  done
  # 只跑本機模式的機器不用設遠端 SSD 的參數
  [ -n "${SSD_MOUNT:-}" ] && mountpoint -q "$SSD_MOUNT" && umount "$SSD_MOUNT" && log "已卸載 $SSD_MOUNT"
  [ -n "${NVME_NQN:-}" ] && find_dev >/dev/null && nvme disconnect -n "$NVME_NQN" >/dev/null && log "已斷線 $NVME_NQN"
  return 0
}

prepare_ssd_local() {
  mkdir -p "$LOCAL_SSD_DIR"
  chown "$OWNER:" "$LOCAL_SSD_DIR"
  log "本機 SSD:$LOCAL_SSD_DIR"
  df -h "$LOCAL_SSD_DIR" | tail -1
}

prepare_ram_local() {
  # L1 一次配好整塊 pinned memory,可用記憶體不夠會在容器裡失敗,先在這裡擋
  local avail_gb
  avail_gb=$(awk '/^MemAvailable:/ {print int($2 / 1048576)}' /proc/meminfo)
  [ "$avail_gb" -gt "$L1_LOCAL_GB" ] || { echo "可用記憶體 ${avail_gb} GiB,不夠 L1 ${L1_LOCAL_GB} GiB"; exit 1; }
  log "本機 RAM:L1 ${L1_LOCAL_GB} GiB(可用 ${avail_gb} GiB)"
}

prepare_ssd() {
  command -v nvme >/dev/null || { echo "缺 nvme-cli:sudo apt install nvme-cli"; exit 1; }
  modprobe nvme-rdma
  retry "cache server $CACHE_SERVER_IP 開機" ping_cache_server
  retry "NVMe-oF 匯出 $NVME_NQN(cache server 的 kvcache-share 服務)" nvme_connect
  local dev; dev=$(find_dev)
  log "遠端 SSD:$dev ($(lsblk -dno SIZE "$dev"))"
  [ -n "$(blkid -o value -s TYPE "$dev" || true)" ] || { echo "$dev 沒有檔案系統,請先手動格式化(例如 sudo mkfs.ext4 $dev)"; exit 1; }
  mkdir -p "$SSD_MOUNT"
  mountpoint -q "$SSD_MOUNT" || mount "$dev" "$SSD_MOUNT"
  [ "$(findmnt -no SOURCE "$SSD_MOUNT")" = "$dev" ] || { echo "$SSD_MOUNT 掛的不是 $dev"; exit 1; }
  mkdir -p "$SSD_MOUNT/lmcache"; touch "$SSD_MOUNT/lmcache/$MARKER"
  chown -R "$OWNER:" "$SSD_MOUNT/lmcache"
  df -h "$SSD_MOUNT" | tail -1
}

prepare_ram() {
  # L1 要用 2 MB hugepages(compose-ram.yaml 的 LMCACHE_L1_HUGEPAGES)
  local need=$((L1_GB * 512)) free
  free=$(awk '/^HugePages_Free:/ {print $2}' /proc/meminfo)
  [ "$free" -ge "$need" ] || { echo "hugepages 不夠:剩 $free 頁,L1 ${L1_GB} GiB 要 $need 頁。先 sudo ./install.sh ram(或重開機讓它配滿)"; exit 1; }
  retry "cache server $CACHE_SERVER_IP 開機" ping_cache_server
  retry "Mooncake master $CACHE_SERVER_IP:$MC_MASTER_PORT(cache server 的 kvcache-share 服務)" mooncake_up
  log "Mooncake master 可連線"
}

case $CMD in
  stop) stop_all; exit 0 ;;
  ssd) prepare_ssd ;;
  ram) prepare_ram ;;
  ssd-local) prepare_ssd_local ;;
  ram-local) prepare_ram_local ;;
  *) echo "$USAGE"; exit 2 ;;
esac

# ── 停掉其他容器 ───────────────────────────────────────
# 只停 compose 工作目錄在 $OWNER_DIR 底下、不屬於本目錄、而且有用 GPU 的容器(要讓出 GPU);
# 別人的容器、不用 GPU 的(例如同一台上的網站 app)都不動。不刪容器。
mapfile -t others < <(docker ps -q | xargs -r docker inspect -f \
  "{{.Name}}	{{index .Config.Labels \"com.docker.compose.project.working_dir\"}}	{{.HostConfig.Runtime}}	{{len .HostConfig.DeviceRequests}}" \
  | awk -F"\t" -v own="$OWNER_DIR" -v here="$HERE" \
    "index(\$2, own) == 1 && \$2 != here && (\$3 == \"nvidia\" || \$4 > 0) {sub(\"^/\", \"\", \$1); print \$1}")
if [ ${#others[@]} -gt 0 ]; then
  log "停止:${others[*]}"
  docker stop -t 60 "${others[@]}" >/dev/null
fi

# ── 清掉 /dev/shm 殘留的 vLLM CPU 快取 ──────────────────
# 用 OffloadingConnector 的 vLLM 被強制停掉時會留下 vllm_offload_*.mmap(每個數十 GB,佔著 RAM、擠到 swap)。
# 只刪沒有程序在用的(fuser 找不到使用者)。
for f in /dev/shm/vllm_offload_*.mmap; do
  [ -e "$f" ] || continue
  command -v fuser >/dev/null || { log "沒有 fuser(psmisc),不清 $f"; continue; }
  if fuser -s "$f" 2>/dev/null; then log "保留 $f(還有程序在用)"; continue; fi
  log "刪除殘留 $f($(du -h "$f" | cut -f1))"
  rm -f "$f"
done

# ── SSD 模式:清空上次留下的 L2,每次啟動都從空的開始 ─────
# LMCache 的 fs L2 從不刪檔(每題約多 0.4 GB),展場每天開機就會清一次;網站重新暖機後才有快取。
# LMCache 開著時刪它的檔會和它記得的內容對不上,所以先停容器。只刪遠端分割區上的 lmcache/,保留標記檔。
if [ "$CMD" = ssd ]; then
  docker compose --env-file "$HERE/config.env" -f "$HERE/compose-ssd.yaml" down 2>/dev/null || true
  [ "$(findmnt -no TARGET "$SSD_MOUNT")" = "$SSD_MOUNT" ] && [ -f "$SSD_MOUNT/lmcache/$MARKER" ]     || { echo "$SSD_MOUNT/lmcache 不是遠端分割區,不清"; exit 1; }
  log "清空 L2:$SSD_MOUNT/lmcache($(du -sh "$SSD_MOUNT/lmcache" | cut -f1))"
  find "$SSD_MOUNT/lmcache" -mindepth 1 -maxdepth 1 ! -name "$MARKER" -exec rm -rf {} +
fi
# 本機 SSD 模式同理。LOCAL_SSD_DIR 是專用資料夾,裡面的東西全刪
if [ "$CMD" = ssd-local ]; then
  docker compose --env-file "$HERE/config.env" -f "$HERE/compose-ssd-local.yaml" down 2>/dev/null || true
  case $LOCAL_SSD_DIR in /home/*/?*) ;; *) echo "LOCAL_SSD_DIR=$LOCAL_SSD_DIR 不在家目錄底下,不清"; exit 1 ;; esac
  log "清空 L2:$LOCAL_SSD_DIR($(du -sh "$LOCAL_SSD_DIR" | cut -f1))"
  find "$LOCAL_SSD_DIR" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
fi

# ── 起對應的 compose(同名服務會依新的 yml 重建)─────────
log "啟動 $CMD 模式:compose-$CMD.yaml"
docker compose --env-file "$HERE/config.env" -f "$HERE/compose-$CMD.yaml" up -d --remove-orphans
[ "$WAIT" = 1 ] || exit 0

# ── 等 vLLM 就緒(載模型約數分鐘)───────────────────────
echo -n "等待 vLLM :$VLLM_PORT 就緒"
for i in $(seq 180); do
  if curl -sf -m 2 "http://127.0.0.1:$VLLM_PORT/v1/models" >/dev/null; then
    echo; log "vLLM 就緒(約 $((i * 5)) 秒)"
    docker ps --format "{{.Names}}\t{{.Status}}" | grep -E "lmcache-daniel|vllm-daniel"
    exit 0
  fi
  echo -n .; sleep 5
done
echo; echo "15 分鐘內未就緒(容器會自動重啟),看 log:docker logs -f vllm-daniel / lmcache-daniel"; exit 1
