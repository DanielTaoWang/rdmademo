#!/usr/bin/env bash
# Cache server 一次性安裝(之後開機自動分享)。在 cache server 上:sudo ./install.sh
#   1. 開機預留 hugepages(/etc/sysctl.d)
#   2. 開機載入 nvmet / nvmet-rdma(/etc/modules-load.d)
#   3. 安裝並啟用 kvcache-share.service(開機自動匯出 SSD、啟動 Mooncake)
# 前置:映像 mooncake-irdma:0.3.13.post1 已 docker load(見 ../README.md)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
[ "$(id -u)" = 0 ] || { echo "請用 sudo 執行"; exit 1; }
set -a; . "$HERE/config.env"; set +a

docker image inspect mooncake-irdma:0.3.13.post1 >/dev/null 2>&1 || {
  echo "缺映像 mooncake-irdma:0.3.13.post1,請先 docker load(見 README)"; exit 1; }

echo "vm.nr_hugepages = $HUGEPAGES" > /etc/sysctl.d/90-kvcache-hugepages.conf
printf 'nvmet\nnvmet-rdma\n' > /etc/modules-load.d/kvcache-nvmet.conf
modprobe nvmet nvmet-rdma
sysctl -q -p /etc/sysctl.d/90-kvcache-hugepages.conf
echo "hugepages: $(cat /proc/sys/vm/nr_hugepages) / $HUGEPAGES"

chmod +x "$HERE/nvmeof-export.sh"
sed "s|@DIR@|$HERE|g" "$HERE/kvcache-share.service" > /etc/systemd/system/kvcache-share.service
systemctl daemon-reload
systemctl enable kvcache-share.service
systemctl restart kvcache-share.service
systemctl --no-pager status kvcache-share.service | head -15
"$HERE/nvmeof-export.sh" status
docker ps --format '{{.Names}}\t{{.Status}}'
