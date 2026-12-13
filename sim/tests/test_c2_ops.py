#!/usr/bin/env python3
# language: python3, file: sim/tests/test_c2_ops.py, target: Linux
# Offline tests for the C2 bookkeeping: session pruning, task resend and the
# shared session key. No sockets, no state file.
import hashlib
import hmac
import sys
import time
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
import c2  # noqa: E402
from lab.config import session_key  # noqa: E402

FAIL = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + ((" · " + detail) if detail and not ok else ""))
    if not ok:
        FAIL.append(name)


def reset() -> None:
    with c2.lock:
        c2.sessions.clear()
        c2.queues.clear()
        c2.results.clear()


def test_key() -> None:
    from lab.config import key_epoch, session_keys
    ep = key_epoch()
    expect = hmac.new(b"lab-dev-secret-change-me",
                      b"lab-beacon-v1:%d" % ep, hashlib.sha256).hexdigest()[:32]
    check("daily key derivation", session_key() == expect, session_key())
    check("verifier accepts today", session_key() in c2._valid_keys())
    check("verifier accepts yesterday", session_key(epoch=ep - 1) in c2._valid_keys())
    check("verifier rejects 2 days old", session_key(epoch=ep - 2) not in c2._valid_keys())
    check("two keys per window", len(session_keys()) == 2)


def test_prune() -> None:
    reset()
    now = time.time()
    c2.sessions["a" * 24] = {"last_seen": now}
    c2.sessions["b" * 24] = {"last_seen": now - c2.SESSION_TTL - 10}
    c2.queues["b" * 24] = [{"sid": "1", "cmd": "x"}]
    c2.prune_sessions()
    check("fresh session kept", "a" * 24 in c2.sessions)
    check("stale session dropped", "b" * 24 not in c2.sessions)
    check("stale queue dropped", "b" * 24 not in c2.queues)


def test_cap() -> None:
    reset()
    now = time.time()
    for i in range(c2.SESSION_MAX + 25):
        vid = f"{i:024x}"
        c2.sessions[vid] = {"last_seen": now - i}
    c2.prune_sessions()
    check("session cap enforced", len(c2.sessions) <= c2.SESSION_MAX,
          str(len(c2.sessions)))


def test_resend() -> None:
    reset()
    vid = "c" * 24
    with c2.lock:
        c2.queues[vid] = [{"sid": "9", "cmd": "whoami",
                           "sent_at": time.time() - c2.RESEND_AFTER - 5,
                           "attempts": 1}]
        c2.results["9"] = {"done": False, "victim": vid, "cmd": "whoami"}
    c2.resend_stale()
    item = c2.queues[vid][0]
    check("stale task requeued", item["sent_at"] == 0, str(item))
    check("attempt counted", item["attempts"] == 2, str(item))

    with c2.lock:
        c2.results["9"]["done"] = True
        c2.queues[vid][0].update(sent_at=time.time() - c2.RESEND_AFTER - 5,
                                 attempts=2)
    c2.resend_stale()
    check("finished task not resent", c2.queues[vid][0]["sent_at"] != 0)


def test_resend_cap() -> None:
    reset()
    vid = "d" * 24
    with c2.lock:
        c2.queues[vid] = [{"sid": "10", "cmd": "x",
                           "sent_at": time.time() - c2.RESEND_AFTER - 5,
                           "attempts": 4}]
        c2.results["10"] = {"done": False, "victim": vid, "cmd": "x"}
    c2.resend_stale()
    check("attempt ceiling respected", c2.queues[vid][0]["sent_at"] != 0)


def main() -> int:
    test_key()
    test_prune()
    test_cap()
    test_resend()
    test_resend_cap()
    reset()
    print()
    if FAIL:
        print(f"{len(FAIL)} FAILED: {FAIL}")
        return 1
    print("c2 ops tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
