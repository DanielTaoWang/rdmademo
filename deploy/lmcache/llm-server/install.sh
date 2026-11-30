#!/usr/bin/env bash
# LLM server 一次性安裝:選定開機要起哪一種,之後每次開機自動接上 cache server、起 vLLM。
#   sudo ./install.sh ssd   開機起 SSD 模式(cache server 的 SSD,NVMe-oF over RDMA)
#   sudo ./install.sh ram   開機起 RAM 模式(cache server 的 RAM,Mooncake over RDMA)
#   sudo ./install.sh ssd-local   開機起本機 SSD 模式(KV 存在本機 NVMe,不需要 cache server)
#   sudo ./install.sh ram-local   開機起本機 RAM 模式(KV 存在本機 RAM,不需要 cache server)
# 各模式不能同時跑(同一張 GPU、同樣的容器名稱)。要換開機模式就用另一個參數再跑一次。
# 做的事:
#   0. 先清掉之前的安裝(不管是哪一種):停用並刪除舊服務、所有 compose 都 down、卸載遠端 SSD、斷線
#   1. config.env 的 MODE 設成選的模式(開機服務只看這個)
#   2. SSD 模式:安裝 nvme-cli、開機載入 nvme-rdma
#      RAM 模式:預留 L1 用的 2 MB hugepages(/etc/sysctl.d,開機生效)
#   3. 安裝並啟用 kvcache-llm.service(開機執行 ./_start.sh boot;cache server 還沒開機就一直等)
#   4. 現在就在背景啟動一次(會停掉 ~/Workspace/daniel 底下其他 compose 起的容器)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
MODE=${1:-}
case $MODE in ssd | ram | ssd-local | ram-local) ;; *) echo "用法:sudo $0 ssd|ram|ssd-local|ram-local"; exit 2 ;; esac
[ "$(id -u)" = 0 ] || { echo "請用 sudo 執行:sudo $0 $MODE"; exit 1; }

# ── 先清掉之前的安裝,不管之前是哪一種(或是手動用 start-*.sh 起的)──
if [ -f /etc/systemd/system/kvcache-llm.service ]; then
  systemctl disable --now kvcache-llm.service 2>/dev/null || true
  rm -f /etc/systemd/system/kvcache-llm.service
  systemctl daemon-reload
fi
"$HERE/_start.sh" stop                     # 所有 compose 都 down、卸載遠端 SSD、NVMe-oF 斷線
rm -f /etc/modules-load.d/kvcache-nvme-rdma.conf
if [ -f /etc/sysctl.d/90-kvcache-llm-hugepages.conf ]; then
  rm -f /etc/sysctl.d/90-kvcache-llm-hugepages.conf
  sysctl -q -w vm.nr_hugepages=0           # 還給系統(正在用的大頁 kernel 不會強制收回)
fi
echo "已清除舊的安裝"

sed -i "s/^MODE=.*/MODE=$MODE/" "$HERE/config.env"
grep -q "^MODE=$MODE$" "$HERE/config.env" || { echo "config.env 沒有 MODE= 這一行"; exit 1; }

if [ "$MODE" = ssd ]; then
  command -v nvme >/dev/null || apt-get install -y nvme-cli
  echo nvme-rdma > /etc/modules-load.d/kvcache-nvme-rdma.conf
  modprobe nvme-rdma
fi

if [ "$MODE" = ram ]; then
  # L1 用 2 MB hugepages 才能整塊登記給 irdma 網卡(4 KB 頁超過 12 GB 失敗,見 ../tests/reg-limit)
  L1_GB=$(. "$HERE/config.env"; echo "$L1_GB")
  pages=$((L1_GB * 512 + 256))             # L1_GB GiB + 0.5 GiB 餘裕
  echo "vm.nr_hugepages = $pages" > /etc/sysctl.d/90-kvcache-llm-hugepages.conf
  sysctl -q -p /etc/sysctl.d/90-kvcache-llm-hugepages.conf
  got=$(cat /proc/sys/vm/nr_hugepages)
  echo "hugepages:$got / $pages(L1 $L1_GB GiB)"
  [ "$got" -ge "$pages" ] || echo "⚠ hugepages 沒配滿(記憶體太碎),重開機後開機時就會配滿"
fi

sed "s|@DIR@|$HERE|g" "$HERE/kvcache-llm.service" > /etc/systemd/system/kvcache-llm.service
systemctl daemon-reload
systemctl enable kvcache-llm.service
systemctl start --no-block kvcache-llm.service
echo "已安裝:開機起 $MODE 模式,現在也在背景啟動中。"
echo "看進度:journalctl -fu kvcache-llm    vLLM:docker logs -f vllm-daniel"
