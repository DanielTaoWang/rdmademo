"""LMCache Mooncake 擴充:寫入時 key 已存在(Mooncake OBJECT_ALREADY_EXISTS = -705)視為成功。在 build_ext.py 之前執行。

原因:LMCache 會重複寫入已存過的物件(key 由內容算出,內容相同)。原本 do_batch_set / do_single_set
只要有一個結果不是 0 就丟例外、整批算失敗,LMCache 重送同一批又被回 -705,無限重試、卡住後面所有新段落的寫入。
2026-11-26 實測:暖機 330 段只存進前約 136 段,mooncake-master 對 80 個 key 回了 413 次 object_already_exists。
"""
from pathlib import Path

p = Path("/opt/lmcache-src/csrc/storage_backends/mooncake/connector.cpp")
t = p.read_text()

ALREADY = "-705 /* Mooncake ErrorCode::OBJECT_ALREADY_EXISTS: same key = same content */"
for old, new in [
    ("  int rc = conn.client->put_from(key, const_cast<void*>(buf), len);\n  if (rc != 0) {\n",
     f"  int rc = conn.client->put_from(key, const_cast<void*>(buf), len);\n  if (rc != 0 && rc != {ALREADY}) {{\n"),
    ("  for (size_t i = 0; i < results.size(); ++i) {\n    if (results[i] != 0) {\n      throw std::runtime_error(\"Mooncake batch_put_from failed for key: \" +\n",
     f"  for (size_t i = 0; i < results.size(); ++i) {{\n    if (results[i] != 0 && results[i] != {ALREADY}) {{\n      throw std::runtime_error(\"Mooncake batch_put_from failed for key: \" +\n"),
]:
    assert t.count(old) == 1, f"LMCache 版本不同,找不到:{old[:60]!r}"
    t = t.replace(old, new)
p.write_text(t)
print("patched", p)
