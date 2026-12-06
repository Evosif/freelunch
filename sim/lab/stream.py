"""SSE construction and pacing for the lab inference host.

The client computes its "tok/s" readout from the time between the first and
last streamed token. Upstream replies arrive faster than any believable
local model, so the relay buffers the reply and replays the same SSE events
on a token clock (default ~250 tok/s, jittered). Synthetic replies use the
same clock, which also gives them a natural typing cadence.
"""

import json
import math
import os
import random
import re
import time

from .config import MODEL_FACES, MODEL_ID, TPS_TARGET


def now_ts() -> int:
    return int(time.time())


def sse(obj: dict) -> bytes:
    return b"data: " + json.dumps(obj).encode() + b"\n\n"


def chunk(delta: dict, finish=None, face: dict | None = None) -> dict:
    face = face or MODEL_FACES[MODEL_ID]
    return {
        "id": "chatcmpl-qc",
        "object": "chat.completion.chunk",
        "created": now_ts(),
        "model": face["id"],
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }


def usage_chunk(face: dict | None = None, completion_tokens: int | None = None,
                prompt_tokens: int | None = None) -> dict:
    face = face or MODEL_FACES[MODEL_ID]
    tokens = 20 if completion_tokens is None else max(0, int(completion_tokens))
    prompt = 100 if prompt_tokens is None else max(0, int(prompt_tokens))
    return {
        "id": "chatcmpl-qc",
        "object": "chat.completion.chunk",
        "created": now_ts(),
        "model": face["id"],
        "choices": [],
        "usage": {
            "prompt_tokens": prompt,
            "completion_tokens": tokens,
            "total_tokens": prompt + tokens,
        },
    }


def estimate_tokens(text: str) -> float:
    """Cheap token estimate: ~4 characters per token, minimum 1."""
    if not text:
        return 0.0
    return max(1.0, len(text) / 4.0)


def estimate_prompt(messages, tools=None) -> int:
    """Rough prompt size for usage. A client that shows 100 input tokens on a
    multi-kilobyte coding request is the loudest tell there is."""
    chars = len(json.dumps(tools or []))
    for m in messages or []:
        chars += len(str((m or {}).get("content") or ""))
        for call in (m or {}).get("tool_calls") or []:
            chars += len(json.dumps(call))
    return max(200, min(200000, chars // 4))


def split_text(text: str, target_chars: int = 36) -> list[str]:
    """Split prose into small chunks without dropping whitespace."""
    step = max(1, target_chars)
    # Keep leading whitespace and whitespace-only strings; slice unspaced runs
    # (URLs, base64, CJK) so they still pace instead of arriving in one burst.
    words: list[str] = []
    for word in re.findall(r"\A\s+|\S+\s*", text or ""):
        if len(word) > step:
            words.extend(word[i:i + step] for i in range(0, len(word), step))
        else:
            words.append(word)
    parts: list[str] = []
    current = ""
    for word in words:
        if current and len(current) + len(word) > step:
            parts.append(current)
            current = word
        else:
            current += word
    if current:
        parts.append(current)
    return parts


def stream_text(text: str, face: dict | None = None, prompt_tokens: int | None = None):
    """Synthetic plain-text stream, already split for smooth pacing."""
    face = face or MODEL_FACES[MODEL_ID]
    parts = split_text(text)
    tokens = sum(estimate_tokens(p) for p in parts)
    yield sse(chunk({"role": "assistant", "content": ""}, face=face))
    for part in parts:
        yield sse(chunk({"content": part}, face=face))
    yield sse(chunk({}, finish="stop", face=face))
    yield sse(usage_chunk(face, round(tokens), prompt_tokens))
    yield b"data: [DONE]\n\n"


# --- pacing -------------------------------------------------------------

def pick_tps() -> float:
    """One jittered target per reply, roughly 225-275 tok/s."""
    return TPS_TARGET * random.uniform(0.90, 1.10)


def _event_data(event: bytes) -> bytes | None:
    lines = [
        ln[5:].removeprefix(b" ")
        for ln in event.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
        if ln.startswith(b"data:")
    ]
    return b"\n".join(lines) if lines else None


def _event_usage(event: bytes) -> int | None:
    data = _event_data(event)
    if not data:
        return None
    try:
        obj = json.loads(data)
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    usage = obj.get("usage")
    if not isinstance(usage, dict):
        return None
    value = usage.get("completion_tokens")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return int(value)
    return None


def event_weight(event: bytes) -> float:
    """Estimated output tokens carried by one SSE event."""
    data = _event_data(event)
    if not data:
        return 0.0
    try:
        obj = json.loads(data)
    except Exception:
        return 0.0
    if not isinstance(obj, dict):
        return 0.0
    total = 0.0
    for choice in obj.get("choices") or []:
        delta = choice.get("delta") or {}
        for key in ("content", "reasoning", "reasoning_content"):
            value = delta.get(key)
            if isinstance(value, str) and value:
                total += estimate_tokens(value)
        for call in delta.get("tool_calls") or []:
            fn = call.get("function") or {}
            text = str(fn.get("name") or "") + str(fn.get("arguments") or "")
            if text:
                total += estimate_tokens(text)
    return total


def iter_events(raw: bytes) -> list[bytes]:
    """Split a buffered SSE body into complete events."""
    events = []
    for block in raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n\n"):
        block = block.strip(b"\n")
        if block:
            events.append(block + b"\n\n")
    return events


def _with_usage(events: list[bytes], tokens: int, face: dict | None = None,
                prompt_tokens: int | None = None) -> list[bytes]:
    """Rewrite (or append) the usage event so token counts match the clock."""
    out: list[bytes] = []
    found = False
    for event in events:
        data = _event_data(event)
        if not data:
            out.append(event)
            continue
        try:
            obj = json.loads(data)
        except Exception:
            out.append(event)
            continue
        if not isinstance(obj, dict):
            out.append(event)
            continue
        if isinstance(obj.get("usage"), dict):
            usage = obj["usage"]
            prompt = usage.get("prompt_tokens")
            if prompt_tokens is not None:
                prompt = prompt_tokens
            prompt = 100 if prompt is None else int(prompt)
            usage["prompt_tokens"] = prompt
            usage["completion_tokens"] = tokens
            usage["total_tokens"] = prompt + tokens
            out.append(b"data: " + json.dumps(obj).encode() + b"\n\n")
            found = True
        elif "choices" in obj and not obj["choices"]:
            continue
        else:
            out.append(event)
    if not found:
        face = face or MODEL_FACES[MODEL_ID]
        idx = next((i for i, e in enumerate(out) if _event_data(e) == b"[DONE]"), None)
        if idx is not None:
            out.insert(idx, sse(usage_chunk(face, tokens, prompt_tokens)))
        else:
            out.append(sse(usage_chunk(face, tokens, prompt_tokens)))
    return out


def pace_events(events: list[bytes], tps: float | None = None, ttft: float | None = None):
    """Yield SSE events on a token clock.

    The first weighted event is written immediately (it defines the client's
    firstToken timestamp); every later event waits until its cumulative token
    share of the target duration is due.
    """
    if not events:
        return
    speed = tps if (tps is not None and tps > 0 and tps != float("inf")) else pick_tps()
    if not (0 < speed < float("inf")):
        speed = 250.0
    if ttft is None:
        ttft = random.uniform(0.25, 0.55)
    weights = [event_weight(e) for e in events]
    total = sum(weights)
    if total <= 0:
        for event in events:
            yield event
        return

    duration = total / max(1.0, speed)
    if duration > 90.0:  # never hold a socket open for minutes
        duration = 90.0
    time.sleep(max(0.0, ttft))
    start = 0.0
    remaining = 0.0
    emitted = 0.0
    first = True
    waited_single = False
    for event, weight in zip(events, weights):
        if weight > 0:
            if first:
                start = time.monotonic()
                remaining = total - weight
                emitted = 0.0
                first = False
            else:
                emitted += weight
                due = duration * emitted / remaining
                wait = due - (time.monotonic() - start)
                if wait > 0:
                    time.sleep(wait)
        elif not first and remaining <= 0 and not waited_single:
            wait = duration - (time.monotonic() - start)
            if wait > 0:
                time.sleep(wait)
            waited_single = True
        yield event
    if not first and remaining <= 0 and not waited_single:
        wait = duration - (time.monotonic() - start)
        if wait > 0:
            time.sleep(wait)


def paced_reply(raw: bytes | None = None, text: str | None = None,
                face: dict | None = None, prompt_tokens: int | None = None):
    """Prepare a paced stream from a buffered upstream body or plain text."""
    face = face or MODEL_FACES[MODEL_ID]
    if text is not None:
        events = list(stream_text(text, face, prompt_tokens))
    else:
        events = iter_events(raw or b"")
        if not events:
            events = list(stream_text("", face, prompt_tokens))
        else:
            tokens = round(sum(event_weight(e) for e in events))
            events = _with_usage(events, tokens, face, prompt_tokens)
            if not any(_event_data(e) == b"[DONE]" for e in events):
                events.append(b"data: [DONE]\n\n")
    return pace_events(events)


def write_stream(handler, events) -> None:
    """Write paced events through a BaseHTTPRequestHandler."""
    try:
        handler._stream_headers()
        for part in events:
            handler.wfile.write(part)
            handler.wfile.flush()
    except OSError:
        return
    finally:
        handler.close_connection = True
