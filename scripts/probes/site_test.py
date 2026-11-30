"""網站功能實測:等暖機,連問幾題,每題記錄 TTFT、114 從 U160 收到的 RDMA 位元組、Mooncake 佔用。

用法:python site_test.py [後端網址=http://127.0.0.1:8000]
"""
import json
import subprocess
import sys
import time

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
DOC = "innodisk-datasheets"
QUESTIONS = [
    "EGPL-21N1 的最大功耗是多少?",
    "Which LAN modules are isolated, and how do they differ?",
    "哪一款功耗最低?",
]


def ssh114(cmd: str) -> str:
    return subprocess.run(["ssh", "10.204.16.114", cmd], capture_output=True, text=True, timeout=60).stdout.strip()


def rx_bytes() -> int:
    return int(ssh114("cat /sys/class/infiniband/irdma1/ports/1/hw_counters/ip4InOctets"))


def mooncake_usage() -> str:
    out = ssh114(
        "ssh -o BatchMode=yes apex-p300@10.10.10.1 'docker logs --tail 1 mooncake-master 2>&1' "
        "| grep -oE 'Mem Storage: [^|]*|Keys: [0-9]+'"
    )
    return " / ".join(out.splitlines())


def wait_ready():
    t0 = time.time()
    last = None
    while True:
        docs = httpx.get(f"{BASE}/api/documents", timeout=10).json()
        d = next(d for d in docs if d["id"] == DOC)
        state = (d["status"], json.dumps(d["lanes"]))
        if state != last:
            print(f"[{time.time() - t0:6.0f}s] {DOC}: {state[0]} {state[1]}", flush=True)
            last = state
        if d["status"] != "warming" and "warming" not in d["lanes"].values():
            return time.time() - t0
        time.sleep(5)


def ask(question: str, history: dict) -> tuple[dict, dict]:
    ttft, text, errors = {}, {}, {}
    with httpx.stream("POST", f"{BASE}/api/chat", json={"document_id": DOC, "question": question, "history": history},
                      timeout=None) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            e = json.loads(line[5:])
            lane = e["lane"]
            if e["type"] == "ttft":
                ttft[lane] = e["seconds"]
            elif e["type"] == "content":
                text[lane] = text.get(lane, "") + e["text"]
            elif e["type"] == "error":
                errors[lane] = f"{e['code']}: {e['message'][:120]}"
    return {"ttft": ttft, "text": text, "errors": errors}, text


print("Mooncake 暖機前:", mooncake_usage(), flush=True)
rx0 = rx_bytes()
warm = wait_ready()
print(f"暖機完成:{warm:.0f} s,114 收到 {(rx_bytes() - rx0) / 2**30:.2f} GiB", flush=True)
print("Mooncake 暖機後:", mooncake_usage(), flush=True)

history = {"remote": []}
for q in QUESTIONS:
    before = rx_bytes()
    t = time.time()
    result, text = ask(q, {})
    got = (rx_bytes() - before) / 2**30
    print(f"\nQ: {q}", flush=True)
    print(f"  遠端 TTFT {result['ttft'].get('remote', 'n/a')}  總時間 {time.time() - t:.1f} s  114 從 U160 收到 {got:.2f} GiB")
    print(f"  遠端回答:{text.get('remote', '')[:200]!r}")
    print(f"  本機 TTFT {result['ttft'].get('local', 'n/a')}")
    print(f"  本機回答:{text.get('local', '')[:200]!r}")
    print(f"  錯誤:{result['errors']}")
print("\nMooncake 最後:", mooncake_usage(), flush=True)
