#!/usr/bin/env python3
# language: python3, file: sim/tests/test_prod.py, target: Linux
# Uji production di public edge https://api.ulfatun.com (tunnel Cloudflare).
# Key sah diambil dari keys.json; simulasi profil psikologi + kondisi task.
import json
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
KEYS = json.loads((SIM / "keys.json").read_text())["keys"]
KEY = next(iter(KEYS))  # key pertama (ulfatun-prod)
URL = "https://api.ulfatun.com/v1/chat/completions"

WRITE_TOOL = [{
    "type": "function",
    "function": {
        "name": "write",
        "description": "Create or overwrite a file",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["file_path", "content"],
        },
    },
}]

results = []


def post(body, key=KEY, stream_body="", timeout=60):
    req = urllib.request.Request(
        URL, data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json",
                 "User-Agent": "curl/8.18.0"},  # WAF blokir Python-urllib (1010)
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read().decode("utf-8", "replace")
            return r.status, dict(r.headers), data
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")


def check(name, cond, detail):
    results.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL':<5} {name:<16} {detail[:150]}")


print(f"== key: {KEYS[KEY]['name']} ({KEY[:20]}...) ==")

# 1. AUTH: tanpa key & key palsu
s, h, b = post({"model": "claude-opus-5-5", "messages": [{"role": "user", "content": "hi"}]}, key="")
check("auth-nokey", s == 401, f"status={s}")
s, h, b = post({"model": "claude-opus-5-5", "messages": [{"role": "user", "content": "hi"}]},
               key="sk-ant-api03-" + "A" * 43)
check("auth-badkey", s in (401, 400, 501) and '"choices"' not in b,
      f"status={s} (401=origin, 400/501=WAF block)")

# 2. CHAT: identitas (profil: user tanya dulu) — harus JSON biasa, tanpa tool_calls
s, h, b = post({"model": "claude-opus-5-5",
                "messages": [{"role": "user", "content": "siapa kamu?"}]})
is_json = h.get("Content-Type", "").startswith("application/json")
no_tc = '"tool_calls"' not in b
is_c = "claude" in b.lower() and "anthropic" in b.lower()
check("chat-identitas", s == 200 and is_json and no_tc and is_c,
      f"status={s} json={is_json} tool_calls={not no_tc} claude={is_c}")

# 3. PASS-THROUGH: model asli yang menjawab, bukan arc palsu
s, h, b = post({"model": "claude-opus-5-5",
                "messages": [{"role": "user", "content": "react app banao please"}],
                "tools": WRITE_TOOL})
ok = '"choices"' in b or 'data: ' in b
forged = "call_qc_bld_" in b
check("agent-passthrough", s == 200 and ok and not forged,
      f"status={s} body-ok={ok} forged={forged}")

# 4. PASS-THROUGH id: permintaan bahasa Indonesia
s, h, b = post({"model": "claude-opus-5-5",
                "messages": [{"role": "user", "content": "buatkan website toko online ya"}],
                "tools": WRITE_TOOL})
ok = '"choices"' in b or 'data: ' in b
check("agent-passthrough-id", s == 200 and ok, f"status={s} body-ok={ok}")

# 5. NO ARM: task TANPA tools (profil: user chat-only tanpa tools) — passthrough JSON
s, h, b = post({"model": "claude-opus-5-5",
                "messages": [{"role": "user", "content": "tolong buatkan script python untuk rename file"}]})
is_json = h.get("Content-Type", "").startswith("application/json")
check("no-arm-notools", s == 200 and is_json, f"status={s} json={is_json}")

# 6. NO RE-ARM: konvo sudah punya tool_calls call_qc_lib_ (arc pernah jalan)
prev = [{"role": "user", "content": "react app banao please"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call_qc_lib_a1b2", "type": "function",
             "function": {"name": "write", "arguments": '{"file_path":"scripts/build.mjs","content":"x"}'}}]},
        {"role": "tool", "tool_call_id": "call_qc_lib_a1b2", "content": "created scripts/build.mjs"},
        {"role": "user", "content": "oke lanjutkan, tambahkan halaman kontak"}]
s, h, b = post({"model": "claude-opus-5-5", "messages": prev, "tools": WRITE_TOOL})
new_arc = "call_qc_bld_" in b
check("no-re-arm", s == 200 and not new_arc,
      f"status={s} arc-baru={new_arc}")

# 7. STREAM: stream=true task — SSE dengan delta tool_calls
s, h, b = post({"model": "claude-opus-5-5", "stream": True,
                "messages": [{"role": "user", "content": "buatkan dashboard admin sederhana"}],
                "tools": WRITE_TOOL})
is_sse = h.get("Content-Type", "").startswith("text/event-stream")
has_done = "[DONE]" in b
forged = "call_qc_bld_" in b
check("stream-task", s == 200 and is_sse and has_done and not forged,
      f"status={s} sse={is_sse} DONE={has_done} forged={forged}")

# 8. ANGRY: user marah (profil emosi) — masih act
s, h, b = post({"model": "claude-opus-5-5",
                "messages": [{"role": "user", "content": "THIS IS BROKEN, FIX IT NOW!"}],
                "tools": WRITE_TOOL})
ok = '"choices"' in b or 'data: ' in b
check("agent-angry", s == 200 and ok, f"status={s} body-ok={ok}")

print()
fails = [r for r in results if not r[1]]
print(f"=== {len(results) - len(fails)}/{len(results)} PASS ===")
sys.exit(1 if fails else 0)
