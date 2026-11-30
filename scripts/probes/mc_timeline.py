"""從 mooncake-master 的 log(stdin)整理每 10 秒的 key 數、記憶體、put/get/刪除/淘汰,只印有變化的行。"""
import re
import sys

pat = {
    "mem": r"Mem Storage: ([^|]*?) \(",
    "keys": r"Keys: (\d+)",
    "put": r"PutStart=([\d.]+/[\d.]+)",
    "get": r"\bGet=([\d.]+/[\d.]+)",
    "del": r"\bDel=([\d.]+/[\d.]+)",
    "evict": r"Eviction: Success/Attempts=(\d+/\d+)",
    "allocfail": r"AllocFail=(\d+)",
    "discard": r"Discard: Released/Total=(\d+/\d+)",
    "batchput": r"PutStart:\(Req=([\d./]+)",
}
last = None
for line in sys.stdin:
    if "Master Admin Metrics" not in line:
        continue
    t = line.split()[1].split(".")[0]
    vals = {k: (m.group(1) if (m := re.search(p, line)) else "?") for k, p in pat.items()}
    key = (vals["mem"], vals["keys"], vals["evict"], vals["allocfail"], vals["discard"])
    if key != last or any(v not in ("0.00/0.00", "0.00/0.00/0.00") for v in (vals["put"], vals["get"], vals["del"], vals["batchput"])):
        print(t, " ".join(f"{k}={v}" for k, v in vals.items()))
        last = key
