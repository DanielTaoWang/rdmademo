"""送一個跟規格書等長、開頭加亂數(不命中快取)的請求，每 0.5 秒記錄 KV 使用率與 preempt 次數。

用法:python preempt_probe.py [vllm=http://10.204.16.114:8001]
"""
import re
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://10.204.16.114:8001"
DOC = Path(r"D:\work\rdmademo\documents\innodisk-datasheets\document.md").read_text(encoding="utf-8")
done = threading.Event()


def metrics():
    t = httpx.get(f"{BASE}/metrics", timeout=5).text
    get = lambda name: float(re.search(rf"^vllm:{name}\{{[^}}]*\}} (\S+)", t, re.M).group(1))
    return get("kv_cache_usage_perc"), get("num_preemptions_total"), get("num_requests_running")


def poll():
    t0 = time.time()
    last = None
    while not done.is_set():
        try:
            usage, pre, run = metrics()
        except Exception as e:  # noqa: BLE001
            print("metrics error", e, flush=True)
            time.sleep(0.5)
            continue
        row = (round(usage * 100, 1), pre, run)
        if row != last:
            print(f"[{time.time() - t0:6.1f}s] usage={row[0]:5.1f}% preempt={pre:.0f} running={run:.0f}", flush=True)
            last = row
        time.sleep(0.5)


threading.Thread(target=poll, daemon=True).start()
model = httpx.get(f"{BASE}/v1/models").json()["data"][0]["id"]
t = time.time()
r = httpx.post(f"{BASE}/v1/chat/completions", timeout=None, json={
    "model": model, "max_tokens": 1,
    "messages": [{"role": "system", "content": f"probe {uuid.uuid4()}\n" + DOC},
                 {"role": "user", "content": "hi"}],
})
done.set()
u = r.json().get("usage")
print(f"done in {time.time() - t:.1f}s usage={u}")
