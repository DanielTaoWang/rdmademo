"""在 114 上跑：照網站流程清 GPU + L1,再問一題，每 0.1 秒記錄 RDMA 收到量，看 TTFT 花在哪。

用法:python3 ttft_timeline.py document.md
"""
import json
import sys
import threading
import time
import urllib.request

V = "http://127.0.0.1:8001"
L = "http://127.0.0.1:8080"
CNT = "/sys/class/infiniband/irdma1/ports/1/hw_counters/ip4InOctets"
doc = open(sys.argv[1], encoding="utf-8").read()


def post(url, body=None):
    data = json.dumps(body).encode() if body is not None else b""
    req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=600)


def rx():
    return int(open(CNT).read())


post(f"{V}/reset_prefix_cache?reset_external=true").read()
post(f"{L}/cache/clear").read()
time.sleep(1)

samples, stop = [], threading.Event()


def sample():
    while not stop.is_set():
        samples.append((time.time(), rx()))
        time.sleep(0.1)


threading.Thread(target=sample, daemon=True).start()
model = json.load(urllib.request.urlopen(f"{V}/v1/models"))["data"][0]["id"]
t0 = time.time()
r = post(f"{V}/v1/chat/completions", {
    "model": model, "stream": True, "max_tokens": 16, "chat_template_kwargs": {"enable_thinking": False},
    "messages": [{"role": "system", "content": doc}, {"role": "user", "content": "EGPL-21N1 的最大功耗是多少?"}],
})
ttft = None
for line in r:
    if line.startswith(b"data:") and b"[DONE]" not in line:
        ttft = ttft or time.time() - t0
stop.set()
time.sleep(0.2)
base = samples[0][1]
print(f"TTFT {ttft:.2f}s")
prev = base
for t, v in samples:
    if t - t0 > ttft + 0.5:
        break
    if v != prev or abs(t - t0 - ttft) < 0.1:
        print(f"{t - t0:6.2f}s  累計 {(v - base) / 2**30:6.2f} GiB  這 0.1s {(v - prev) / 2**30 / 0.1:5.1f} GiB/s")
    prev = v
