"""在 114 上跑：比較同一題「命中 GPU」和「從 L2 讀回」的 TTFT,看讀完 L2 之後那段花在哪。

命中 GPU 時，只剩算最後沒滿一格的 tokens;兩者的差就是 L1 → GPU 的搬移和排程。
用法:python3 tail_probe.py document.md
"""
import json
import sys
import time
import urllib.request

V = "http://127.0.0.1:8001"
L = "http://127.0.0.1:8080"
doc = open(sys.argv[1], encoding="utf-8").read()


def post(url, body=None):
    data = json.dumps(body).encode() if body is not None else b""
    req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=600)


def ask(model):
    t0 = time.time()
    r = post(f"{V}/v1/chat/completions", {
        "model": model, "stream": True, "max_tokens": 1, "chat_template_kwargs": {"enable_thinking": False},
        "stream_options": {"include_usage": True},
        "messages": [{"role": "system", "content": doc}, {"role": "user", "content": "EGPL-21N1 的最大功耗是多少?"}],
    })
    ttft, usage = None, None
    for line in r:
        if not line.startswith(b"data:") or b"[DONE]" in line:
            continue
        ttft = ttft or time.time() - t0
        usage = json.loads(line[5:]).get("usage") or usage
    return ttft, usage


def reset():
    post(f"{V}/reset_prefix_cache?reset_external=true").read()
    post(f"{L}/cache/clear").read()
    time.sleep(1)


model = json.load(urllib.request.urlopen(f"{V}/v1/models"))["data"][0]["id"]
for i in range(2):
    reset()
    ttft, usage = ask(model)
    print(f"從 L2 讀回  TTFT {ttft:.2f}s  {usage}")
    ttft, usage = ask(model)
    print(f"命中 GPU    TTFT {ttft:.2f}s  {usage}")
