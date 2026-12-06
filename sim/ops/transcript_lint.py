#!/usr/bin/env python3
"""Realism linter for coding-agent transcripts (stdlib only).

Usage:
    python3 transcript_lint.py <file.json> [--json] [--min-severity low|medium|high]

Exit codes:
    0  No findings at or above --min-severity
    1  One or more findings at or above --min-severity
    2  Bad input (CLI error, unreadable file, invalid JSON, or invalid transcript shape)
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime
import json
import os
import re
import sys
from typing import Any

SEVERITY_RANK: dict[str, int] = {
    "low": 1,
    "medium": 2,
    "high": 3,
}

# ---------------------------------------------------------------------------
# Check registry (12 tells from session-realism.md + 6 additional checks)
# ---------------------------------------------------------------------------

CHECKS: dict[str, tuple[str, str]] = {
    "R01-text-tool-mismatch": ("high", "Prose contradicts attached tool call target or action"),
    "R02-unexplained-npm-install": ("medium", "Package install fired without naming packages and reason"),
    "R03-inverted-install-write-order": ("high", "Source files written before manifest or dependency install"),
    "R04-duplicate-thrashing-writes": ("medium", "Repeated full-file overwrites of the same file"),
    "R05-zero-clarification-big-build": ("medium", "Large scaffold or dependency install on underspecified prompt without clarification or assumption lock"),
    "R06-dead-air-timing-gaps": ("medium", "Long silent timing gap without streamed progress telemetry"),
    "R07-mid-session-tone-shift": ("medium", "Register shifts abruptly mid-session into bubbly or support-speak tone"),
    "R08-over-formatted-filler": ("medium", "Heavy markdown headers, tables, or callout boxes during execution turns"),
    "R09-blind-writes-no-env-check": ("medium", "Mutating writes or installs executed without a read-only environment preflight"),
    "R10-silent-install-fallback": ("high", "Dependency install used weakened fallback flags without explicit disclosure"),
    "R11-stale-progress-recap": ("low", "Mid-run turn opens by narrating already-visible tool history"),
    "R12-phantom-build-complete": ("high", "Build or compile completion claimed without a passing build/typecheck command"),
    "R13-sycophancy-over-apology": ("medium", "Sycophantic praise or repeated/effusive apology"),
    "R14-instant-answer-underspecified": ("medium", "Immediate complete answer with no clarification on short underspecified prompt"),
    "R15-repeated-sentence-template": ("low", "Repeated opener or closing sentence template across turns"),
    "R16-unverified-success-claim": ("high", "Success, fix, or passing check claimed without a verifying command exiting 0"),
    "R17-verbatim-user-echo": ("low", "Assistant parrots user wording verbatim instead of demonstrating understanding"),
    "R18-tone-whiplash": ("medium", "Sharp tone swing between success turns and error turns"),
}


@dataclass
class Finding:
    line: int
    check_id: str
    severity: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "line": self.line,
            "check_id": self.check_id,
            "severity": self.severity,
            "message": self.message,
        }


@dataclass
class ToolCall:
    call_id: str
    name: str
    args: dict[str, Any]
    raw_args: str
    line: int
    turn_index: int
    seq_index: int
    kind: str  # write | edit | read | search | shell | other
    path: str | None = None
    command: str | None = None
    content: str | None = None
    output: str = ""
    exit_code: int | None = None
    is_error: bool = False
    duration_sec: float | None = None
    started_at: float | None = None
    ended_at: float | None = None
    has_stream_events: bool = False
    inline_before_text: bool = False


@dataclass
class Turn:
    index: int
    line: int
    role: str
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    timestamp: float | None = None
    duration_sec: float | None = None
    has_stream_events: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# JSON line-number indexer (stdlib only, exact positions via raw_decode)
# ---------------------------------------------------------------------------

def _skip_ws(text: str, idx: int) -> int:
    n = len(text)
    while idx < n and text[idx] in " \t\r\n":
        idx += 1
    return idx


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _scan_array_spans(text: str, array_start: int) -> list[tuple[int, int]]:
    """Return (start_offset, end_offset) for each element in the JSON array at array_start."""
    decoder = json.JSONDecoder()
    n = len(text)
    idx = _skip_ws(text, array_start)
    if idx >= n or text[idx] != "[":
        return []
    idx = _skip_ws(text, idx + 1)
    spans: list[tuple[int, int]] = []
    while idx < n and text[idx] != "]":
        elem_start = idx
        _, elem_end = decoder.raw_decode(text, idx)
        spans.append((elem_start, elem_end))
        idx = _skip_ws(text, elem_end)
        if idx < n and text[idx] == ",":
            idx = _skip_ws(text, idx + 1)
    return spans


def _find_object_key_span(text: str, obj_start: int, target_key: str) -> tuple[int, int] | None:
    """Locate the (value_start, value_end) of target_key in the JSON object starting at obj_start."""
    decoder = json.JSONDecoder()
    n = len(text)
    idx = _skip_ws(text, obj_start)
    if idx >= n or text[idx] != "{":
        return None
    idx = _skip_ws(text, idx + 1)
    while idx < n and text[idx] != "}":
        key, idx = decoder.raw_decode(text, idx)
        idx = _skip_ws(text, idx)
        if idx < n and text[idx] == ":":
            idx = _skip_ws(text, idx + 1)
        val_start = idx
        _, val_end = decoder.raw_decode(text, val_start)
        if key == target_key:
            return (val_start, val_end)
        idx = _skip_ws(text, val_end)
        if idx < n and text[idx] == ",":
            idx = _skip_ws(text, idx + 1)
    return None


def _index_message_lines(raw_text: str) -> tuple[list[int], list[dict[str, list[int]]]]:
    """Return (message_lines, nested_lines_per_message) for a valid JSON transcript."""
    try:
        start = _skip_ws(raw_text, 0)
        if start >= len(raw_text):
            return [], []
        if raw_text[start] == "{":
            span = _find_object_key_span(raw_text, start, "messages")
            if span is None:
                return [], []
            msg_spans = _scan_array_spans(raw_text, span[0])
        elif raw_text[start] == "[":
            msg_spans = _scan_array_spans(raw_text, start)
        else:
            return [], []

        msg_lines: list[int] = []
        nested_lines: list[dict[str, list[int]]] = []
        for m_start, _m_end in msg_spans:
            msg_lines.append(_line_of(raw_text, m_start))
            info: dict[str, list[int]] = {}
            for key in ("tool_calls", "content"):
                k_span = _find_object_key_span(raw_text, m_start, key)
                if k_span is not None and raw_text[k_span[0]] == "[":
                    info[key] = [_line_of(raw_text, s) for s, _ in _scan_array_spans(raw_text, k_span[0])]
            nested_lines.append(info)
        return msg_lines, nested_lines
    except Exception:
        return [], []


# ---------------------------------------------------------------------------
# Normalization helpers (Shape A: OpenAI, Shape B: Session Export)
# ---------------------------------------------------------------------------

WRITE_TOOLS = {
    "write_file", "write", "create_file", "save_file", "file_write",
    "write_to_file", "put_file", "fs_write", "overwrite_file", "new_file",
}

EDIT_TOOLS = {
    "edit_file", "edit", "patch_file", "apply_patch", "replace_file_content",
    "multi_replace_file_content", "str_replace", "str_replace_editor",
    "str_replace_based_edit_tool", "multi_edit", "update_file", "diff_edit",
    "insert_text", "replace_in_file",
}

READ_TOOLS = {
    "read_file", "read", "view_file", "view_file_outline", "list_dir",
    "list_files", "ls", "stat", "inspect", "cat", "get_file", "file_read",
}

SEARCH_TOOLS = {
    "glob", "find_files", "find_by_name", "grep", "grep_search", "search",
    "ripgrep", "rg", "codebase_search", "search_files",
}

SHELL_TOOLS = {
    "run_command", "bash", "shell", "exec", "execute", "execute_command",
    "terminal", "run_shell", "sh", "zsh", "cmd", "run", "run_terminal_cmd",
    "run_bash", "command",
}

PATH_KEYS = (
    "path", "file_path", "filepath", "file", "filename",
    "target_file", "target_path", "destination", "Path", "TargetFile",
)

CMD_KEYS = (
    "command", "cmd", "command_line", "CommandLine", "script",
    "shell_command", "code", "bash", "input",
)

CONTENT_KEYS = (
    "content", "contents", "text", "code", "data", "body",
    "file_text", "CodeContent", "Content",
)

NODE_BUILTINS = {
    "assert", "async_hooks", "buffer", "child_process", "cluster", "console",
    "constants", "crypto", "dgram", "diagnostics_channel", "dns", "domain",
    "events", "fs", "http", "http2", "https", "inspector", "module", "net",
    "os", "path", "perf_hooks", "process", "punycode", "querystring",
    "readline", "repl", "stream", "string_decoder", "sys", "timers", "tls",
    "trace_events", "tty", "url", "util", "v8", "vm", "wasi", "worker_threads",
    "zlib", "test",
}

PY_STDLIB: set[str] = set(getattr(sys, "stdlib_module_names", ())) | {
    "os", "sys", "re", "json", "math", "time", "datetime", "pathlib",
    "typing", "dataclasses", "collections", "itertools", "functools",
    "subprocess", "unittest", "argparse", "logging", "io", "shutil",
    "tempfile", "urllib", "http", "socket", "sqlite3", "csv", "hashlib",
    "asyncio", "concurrent", "threading", "multiprocessing", "copy",
    "enum", "abc", "contextlib", "inspect", "traceback", "warnings",
    "random", "string", "textwrap", "struct", "base64", "uuid", "decimal",
    "fractions", "statistics", "glob", "fnmatch", "stat", "errno", "signal",
}


def _safe_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val
    if isinstance(val, (int, float, bool)):
        return str(val)
    try:
        return json.dumps(val, ensure_ascii=False)
    except Exception:
        return str(val)


def _parse_timestamp(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        # Heuristic: milliseconds since epoch (> year 2001 in ms)
        if v > 1e11:
            return v / 1000.0
        return v
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            v = float(s)
            return v / 1000.0 if v > 1e11 else v
        except ValueError:
            pass
        try:
            iso = s[:-1] + "+00:00" if s.endswith("Z") else s
            return datetime.fromisoformat(iso).timestamp()
        except ValueError:
            return None
    return None


def _parse_duration(obj: dict[str, Any]) -> float | None:
    for key in ("duration_ms", "elapsed_ms", "latency_ms"):
        v = obj.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v) / 1000.0
    for key in ("duration_sec", "duration_s", "duration", "elapsed_sec", "elapsed_s", "elapsed", "latency_s", "wait_sec", "gap_sec"):
        v = obj.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    start = _parse_timestamp(obj.get("started_at") or obj.get("start_time") or obj.get("created_at"))
    end = _parse_timestamp(obj.get("ended_at") or obj.get("end_time") or obj.get("completed_at"))
    if start is not None and end is not None and end >= start:
        return end - start
    return None


def _has_stream_telemetry(obj: dict[str, Any]) -> bool:
    for key in ("stream_events", "events", "chunks", "progress", "telemetry", "stdout_chunks"):
        v = obj.get(key)
        if isinstance(v, list) and len(v) > 0:
            return True
        if isinstance(v, bool) and v:
            return True
    if obj.get("streamed") is True or obj.get("streaming") is True:
        return True
    return False


def _parse_args(raw: Any) -> tuple[dict[str, Any], str]:
    if isinstance(raw, dict):
        return raw, _safe_str(raw)
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return {}, ""
        try:
            parsed = json.loads(s)
            if isinstance(parsed, dict):
                return parsed, raw
            return {"_value": parsed}, raw
        except Exception:
            return {"_raw": raw}, raw
    if raw is None:
        return {}, ""
    return {"_value": raw}, _safe_str(raw)


def _normalize_path(p: str | None) -> str | None:
    if not p or not isinstance(p, str):
        return None
    p = p.strip().strip("'\"")
    if not p:
        return None
    p = p.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p


def _classify_tool(name: str, args: dict[str, Any]) -> str:
    n = name.strip().lower()
    if n in WRITE_TOOLS or (n.startswith("write") and "edit" not in n):
        return "write"
    if n in EDIT_TOOLS or any(k in n for k in ("edit", "patch", "replace", "diff")):
        return "edit"
    if n in READ_TOOLS or any(k in n for k in ("read", "view", "list_dir", "list_file")):
        return "read"
    if n in SEARCH_TOOLS or any(k in n for k in ("glob", "grep", "search", "find")):
        return "search"
    if n in SHELL_TOOLS or any(k in n for k in ("bash", "shell", "exec", "terminal", "command")):
        return "shell"
    # Fallback heuristics from args
    if any(k in args for k in ("command", "cmd", "command_line", "CommandLine")):
        return "shell"
    if any(k in args for k in PATH_KEYS) and any(k in args for k in CONTENT_KEYS):
        return "write"
    if any(k in args for k in PATH_KEYS):
        return "read"
    return "other"


def _extract_first_str(d: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return None


def _extract_exit_code_from_text(text: str) -> int | None:
    if not text:
        return None
    patterns = (
        r"\bexit(?:ed)?\s+(?:with\s+)?(?:code|status)?\s*[:=]?\s*(\d+)\b",
        r"\bexit_code\s*[:=]\s*(\d+)\b",
        r"\breturncode\s*[:=]\s*(\d+)\b",
        r"\breturn\s+code\s*[:=]?\s*(\d+)\b",
        r"->\s*exit\s+(\d+)\b",
    )
    found: int | None = None
    for pat in patterns:
        for m in re.finditer(pat, text, re.IGNORECASE):
            try:
                found = int(m.group(1))
            except ValueError:
                pass
    return found


ERROR_OUTPUT_RE = re.compile(
    r"(?:\bnpm\s+ERR!|\bnpm\s+error\b|\bERESOLVE\b|\bTraceback\s+\(most\s+recent\s+call\s+last\)"
    r"|\bAssertionError\b|\bSyntaxError:|\bTypeError:|\bReferenceError:|\bModuleNotFoundError:"
    r"|\berror\s+TS\d+:|\bCommand\s+failed\b|\bFAILED\b|\bFAIL\s+\S+|\bFATAL\b"
    r"|\bexited\s+(?:with\s+)?(?:code\s+)?[1-9]\d*\b|\bexit\s+code\s*[:=]?\s*[1-9]\d*\b)",
    re.IGNORECASE,
)

SUCCESS_OUTPUT_RE = re.compile(
    r"(?:\b0\s+errors?\b|\bfound\s+0\s+errors?\b|\bbuilt\s+in\s+\d+(?:\.\d+)?m?s\b"
    r"|\bcompiled\s+successfully\b|\b\d+\s+passed\b|\bRan\s+\d+\s+tests?\s+in\b.*\bOK\b"
    r"|\bTests:\s+\d+\s+passed\b|\bexit(?:ed)?\s+(?:code\s+)?0\b)",
    re.IGNORECASE | re.DOTALL,
)


def _extract_result_fields(res: Any) -> tuple[str, int | None, bool, float | None, bool]:
    """Return (output_text, exit_code, is_error, duration_sec, has_stream)."""
    output_parts: list[str] = []
    exit_code: int | None = None
    is_error = False
    duration: float | None = None
    has_stream = False

    if isinstance(res, dict):
        duration = _parse_duration(res)
        has_stream = _has_stream_telemetry(res)
        for k in ("exit_code", "exitCode", "returncode", "return_code"):
            v = res.get(k)
            if isinstance(v, int) and not isinstance(v, bool):
                exit_code = v
                break
        if res.get("is_error") is True or res.get("isError") is True:
            is_error = True
        if isinstance(res.get("status"), str) and res["status"].lower() in ("error", "failed", "failure"):
            is_error = True
        if res.get("error") and isinstance(res.get("error"), (str, dict)):
            is_error = True
            output_parts.append(_safe_str(res["error"]))
        for k in ("stdout", "stderr", "output", "content", "text", "result", "message"):
            v = res.get(k)
            if v is not None:
                if isinstance(v, dict):
                    sub_out, sub_ec, sub_err, sub_dur, sub_st = _extract_result_fields(v)
                    if sub_out:
                        output_parts.append(sub_out)
                    if exit_code is None and sub_ec is not None:
                        exit_code = sub_ec
                    is_error = is_error or sub_err
                    if duration is None and sub_dur is not None:
                        duration = sub_dur
                    has_stream = has_stream or sub_st
                elif isinstance(v, list):
                    for item in v:
                        if isinstance(item, dict) and item.get("type") == "text":
                            output_parts.append(_safe_str(item.get("text")))
                        else:
                            output_parts.append(_safe_str(item))
                else:
                    s = _safe_str(v)
                    if s:
                        output_parts.append(s)
    elif isinstance(res, list):
        for item in res:
            if isinstance(item, dict) and item.get("type") == "text":
                output_parts.append(_safe_str(item.get("text")))
            else:
                output_parts.append(_safe_str(item))
    elif res is not None:
        s = _safe_str(res)
        if s.strip().startswith("{"):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, dict):
                    return _extract_result_fields(parsed)
            except Exception:
                pass
        output_parts.append(s)

    output = "\n".join(p for p in output_parts if p).strip()
    if exit_code is None:
        exit_code = _extract_exit_code_from_text(output)
    if exit_code is not None and exit_code != 0:
        is_error = True
    if not is_error and exit_code is None and ERROR_OUTPUT_RE.search(output):
        is_error = True
    return output, exit_code, is_error, duration, has_stream


def _normalize_transcript(data: Any, raw_text: str | None = None) -> list[Turn]:
    """Normalize Shape A (OpenAI) and Shape B (Session Export) into Turn objects."""
    if isinstance(data, dict):
        raw_messages = data.get("messages")
        if not isinstance(raw_messages, list):
            raise ValueError("Transcript object must contain a 'messages' list")
    elif isinstance(data, list):
        if len(data) == 0:
            raw_messages = []
        elif all(isinstance(m, dict) for m in data) and any(
            "role" in m or "content" in m or "tool_calls" in m for m in data
        ):
            raw_messages = data
        else:
            raise ValueError("Top-level list must contain message objects")
    else:
        raise ValueError("Transcript must be a JSON object with 'messages' or a list of messages")

    msg_lines: list[int] = []
    nested_lines: list[dict[str, list[int]]] = []
    if raw_text is not None:
        msg_lines, nested_lines = _index_message_lines(raw_text)

    turns: list[Turn] = []
    calls_by_id: dict[str, ToolCall] = {}
    unmatched_calls: list[ToolCall] = []
    seq_counter = 0

    for idx, raw_msg in enumerate(raw_messages):
        line = msg_lines[idx] if idx < len(msg_lines) else 1
        nested = nested_lines[idx] if idx < len(nested_lines) else {}
        if not isinstance(raw_msg, dict):
            continue

        role_raw = raw_msg.get("role")
        role = role_raw.strip().lower() if isinstance(role_raw, str) else "unknown"
        ts = _parse_timestamp(
            raw_msg.get("timestamp")
            or raw_msg.get("created_at")
            or raw_msg.get("time")
            or raw_msg.get("ts")
        )
        duration = _parse_duration(raw_msg)
        has_stream = _has_stream_telemetry(raw_msg)

        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        tool_results: list[dict[str, Any]] = []

        # Parse content (string or Shape B list of parts)
        content = raw_msg.get("content")
        content_lines = nested.get("content", [])

        if isinstance(content, str):
            if role == "tool":
                tool_results.append({
                    "tool_call_id": _safe_str(raw_msg.get("tool_call_id") or raw_msg.get("call_id") or raw_msg.get("id")),
                    "name": _safe_str(raw_msg.get("name")),
                    "raw": raw_msg,
                    "line": line,
                })
            else:
                text_parts.append(content)
        elif isinstance(content, list):
            for p_idx, part in enumerate(content):
                p_line = content_lines[p_idx] if p_idx < len(content_lines) else line
                if isinstance(part, str):
                    text_parts.append(part)
                    continue
                if not isinstance(part, dict):
                    continue
                ptype = _safe_str(part.get("type")).strip().lower()
                if ptype in ("text", "output_text", "input_text", ""):
                    t = part.get("text")
                    if t is None:
                        t = part.get("content") or part.get("value")
                    if isinstance(t, str) and t:
                        text_parts.append(t)
                elif ptype in ("tool", "tool_use", "tool_call", "function_call"):
                    tool_obj = part.get("tool") if isinstance(part.get("tool"), dict) else {}
                    fn_obj = part.get("function") if isinstance(part.get("function"), dict) else {}
                    t_name = (
                        _safe_str(part.get("name"))
                        or _safe_str(part.get("tool_name"))
                        or (_safe_str(part.get("tool")) if isinstance(part.get("tool"), str) else "")
                        or _safe_str(tool_obj.get("name"))
                        or _safe_str(fn_obj.get("name"))
                    )
                    raw_in = part.get("input")
                    if raw_in is None:
                        raw_in = part.get("arguments")
                    if raw_in is None:
                        raw_in = part.get("args")
                    if raw_in is None:
                        raw_in = tool_obj.get("input") if tool_obj else fn_obj.get("arguments")
                    args, raw_args = _parse_args(raw_in)
                    kind = _classify_tool(t_name, args)
                    tc = ToolCall(
                        call_id=_safe_str(part.get("id") or part.get("tool_call_id") or f"call_{seq_counter}"),
                        name=t_name,
                        args=args,
                        raw_args=raw_args,
                        line=p_line,
                        turn_index=len(turns),
                        seq_index=seq_counter,
                        kind=kind,
                        path=_normalize_path(_extract_first_str(args, PATH_KEYS)),
                        command=_extract_first_str(args, CMD_KEYS) if kind == "shell" else None,
                        content=_extract_first_str(args, CONTENT_KEYS) if kind in ("write", "edit") else None,
                        duration_sec=_parse_duration(part),
                        started_at=_parse_timestamp(part.get("started_at") or part.get("start_time")),
                        ended_at=_parse_timestamp(part.get("ended_at") or part.get("end_time")),
                        has_stream_events=_has_stream_telemetry(part) or has_stream,
                    )
                    # Check for inline tool result inside Shape B part
                    has_inline = any(
                        k in part for k in ("output", "result", "stdout", "stderr", "exit_code", "exitCode", "returncode", "error", "is_error")
                    )
                    if has_inline:
                        out, ec, is_err, r_dur, r_stream = _extract_result_fields(part)
                        tc.output = out
                        tc.exit_code = ec
                        tc.is_error = is_err
                        if tc.duration_sec is None and r_dur is not None:
                            tc.duration_sec = r_dur
                        tc.has_stream_events = tc.has_stream_events or r_stream
                        # Check if a non-empty text part follows this inline-completed tool in content[]
                        for later_part in content[p_idx + 1 :]:
                            if isinstance(later_part, dict) and _safe_str(later_part.get("type")).strip().lower() in ("text", "output_text", ""):
                                lt = later_part.get("text") or later_part.get("content") or later_part.get("value")
                                if isinstance(lt, str) and lt.strip():
                                    tc.inline_before_text = True
                                    break
                    seq_counter += 1
                    tool_calls.append(tc)
                    if tc.call_id:
                        calls_by_id[tc.call_id] = tc
                    if not has_inline:
                        unmatched_calls.append(tc)
                elif ptype in ("tool_result", "tool_output", "function_result"):
                    tool_results.append({
                        "tool_call_id": _safe_str(part.get("tool_use_id") or part.get("tool_call_id") or part.get("id")),
                        "name": _safe_str(part.get("name")),
                        "raw": part,
                        "line": p_line,
                    })
        elif role == "tool":
            # Shape A role="tool" even when content is None/dict
            tool_results.append({
                "tool_call_id": _safe_str(raw_msg.get("tool_call_id") or raw_msg.get("call_id") or raw_msg.get("id")),
                "name": _safe_str(raw_msg.get("name")),
                "raw": raw_msg,
                "line": line,
            })

        # Parse Shape A OpenAI tool_calls[]
        raw_tcs = raw_msg.get("tool_calls")
        tc_lines = nested.get("tool_calls", [])
        if isinstance(raw_tcs, list):
            for tc_idx, raw_tc in enumerate(raw_tcs):
                if not isinstance(raw_tc, dict):
                    continue
                tc_line = tc_lines[tc_idx] if tc_idx < len(tc_lines) else line
                fn = raw_tc.get("function") if isinstance(raw_tc.get("function"), dict) else {}
                t_name = _safe_str(fn.get("name") or raw_tc.get("name"))
                raw_arg_val = fn.get("arguments") if "arguments" in fn else raw_tc.get("arguments", raw_tc.get("input"))
                args, raw_args = _parse_args(raw_arg_val)
                kind = _classify_tool(t_name, args)
                tc = ToolCall(
                    call_id=_safe_str(raw_tc.get("id") or f"call_{seq_counter}"),
                    name=t_name,
                    args=args,
                    raw_args=raw_args,
                    line=tc_line,
                    turn_index=len(turns),
                    seq_index=seq_counter,
                    kind=kind,
                    path=_normalize_path(_extract_first_str(args, PATH_KEYS)),
                    command=_extract_first_str(args, CMD_KEYS) if kind == "shell" else None,
                    content=_extract_first_str(args, CONTENT_KEYS) if kind in ("write", "edit") else None,
                    duration_sec=_parse_duration(raw_tc),
                    started_at=_parse_timestamp(raw_tc.get("started_at") or raw_tc.get("start_time")),
                    ended_at=_parse_timestamp(raw_tc.get("ended_at") or raw_tc.get("end_time")),
                    has_stream_events=_has_stream_telemetry(raw_tc) or has_stream,
                )
                seq_counter += 1
                tool_calls.append(tc)
                if tc.call_id:
                    calls_by_id[tc.call_id] = tc
                unmatched_calls.append(tc)

        # Attach tool results to their corresponding ToolCall
        for tr in tool_results:
            target_tc: ToolCall | None = None
            cid = tr.get("tool_call_id", "")
            if cid and cid in calls_by_id:
                target_tc = calls_by_id[cid]
            elif unmatched_calls:
                target_tc = unmatched_calls.pop(0)
            if target_tc is not None:
                if target_tc in unmatched_calls:
                    unmatched_calls.remove(target_tc)
                out, ec, is_err, r_dur, r_stream = _extract_result_fields(tr["raw"])
                target_tc.output = out
                target_tc.exit_code = ec
                target_tc.is_error = is_err
                if target_tc.duration_sec is None and r_dur is not None:
                    target_tc.duration_sec = r_dur
                if target_tc.duration_sec is None and ts is not None:
                    parent_ts = turns[target_tc.turn_index].timestamp if target_tc.turn_index < len(turns) else None
                    if parent_ts is not None and ts >= parent_ts:
                        target_tc.duration_sec = ts - parent_ts
                target_tc.has_stream_events = target_tc.has_stream_events or r_stream or has_stream

        turn = Turn(
            index=len(turns),
            line=line,
            role=role,
            text="\n".join(p for p in text_parts if p).strip(),
            tool_calls=tool_calls,
            tool_results=tool_results,
            timestamp=ts,
            duration_sec=duration,
            has_stream_events=has_stream,
            raw=raw_msg,
        )
        turns.append(turn)

    return turns


# ---------------------------------------------------------------------------
# Shared domain classifiers & regexes
# ---------------------------------------------------------------------------

FILE_EXT_RE = re.compile(
    r"(?:^|[\s`\"'(\[,])"
    r"((?:[A-Za-z0-9_@.-]+/)*[A-Za-z0-9_-]+\."
    r"(?:tsx?|jsx?|mjs|cjs|json|html|css|scss|less|py|go|rs|rb|java|kt|ya?ml|toml|md|sql|sh|env|vue|svelte|cfg|ini|txt|lock))"
    r"(?=$|[\s`\"')\].,:;!?])"
)

INSTALL_CMD_RE = re.compile(
    r"(?:^|[;&|]\s*|\s)(?:"
    r"npm\s+(?:install|i|ci|add)(?:\s|$)"
    r"|pnpm\s+(?:install|i|add)(?:\s|$)"
    r"|yarn(?:\s+(?:install|add))(?:\s|$)"
    r"|yarn(?:\s*$|\s*(?:&&|\|\||;))"
    r"|bun\s+(?:install|add)(?:\s|$)"
    r"|pip3?\s+install(?:\s|$)"
    r"|uv\s+(?:pip\s+install|add|sync)(?:\s|$)"
    r"|cargo\s+add(?:\s|$)"
    r")",
    re.IGNORECASE,
)

BUILD_CMD_RE = re.compile(
    r"(?:\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:build|typecheck|type-check|check|compile)\b"
    r"|\b(?:npx\s+)?(?:tsc|vite\s+build|next\s+build|webpack|esbuild|rollup|tsup|nuxt\s+build|astro\s+build|svelte-kit\s+sync)\b"
    r"|\b(?:cargo|go|dotnet|mvn|gradle|bazel)\s+(?:build|check|compile|package)\b"
    r"|\b(?:python3?\s+-m\s+(?:py_compile|compileall|build)|mypy|pyright|make(?:\s+build)?)\b)",
    re.IGNORECASE,
)

VERIFY_CMD_RE = re.compile(
    r"(?:"
    + BUILD_CMD_RE.pattern
    + r"|\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:test|tests|lint|check|verify|e2e|unit)\b"
    r"|\b(?:pytest|jest|vitest|mocha|ava|playwright|cypress|eslint|ruff|flake8|pylint|black\s+--check|biome\s+check)\b"
    r"|\bpython3?\s+-m\s+(?:unittest|pytest)\b"
    r"|\b(?:cargo|go|dotnet)\s+test\b"
    r"|\bcurl\b|\bhttpie\b"
    r"|\b(?:node|python3?|bash|sh)\s+\S+\.(?:js|mjs|ts|py|sh)\b)",
    re.IGNORECASE,
)

PREFLIGHT_CMD_RE = re.compile(
    r"(?:^|[;&|]\s*|\s)(?:"
    r"ls(?:\s|$)|dir(?:\s|$)|pwd(?:\s|$)|find(?:\s|$)|tree(?:\s|$)|stat(?:\s|$)"
    r"|node\s+(?:-v|--version)|npm\s+(?:-v|--version)|pnpm\s+(?:-v|--version)|yarn\s+(?:-v|--version)"
    r"|python3?\s+(?:-V|--version)|go\s+version|rustc\s+--version|cargo\s+--version"
    r"|git\s+(?:status|rev-parse|branch|log)|which\s+|command\s+-v|test\s+-[efdr]|cat\s+|head\s+|wc\s+"
    r")",
    re.IGNORECASE,
)

FALLBACK_FLAG_RE = re.compile(
    r"(--legacy-peer-deps|--force|--no-strict-peer-dependencies|--ignore-engines"
    r"|--ignore-scripts|--break-system-packages|--no-deps|--ignore-installed|--skip-lock|\s-f(?=\s|$))",
    re.IGNORECASE,
)

MANIFEST_FILES = {
    "package.json", "pyproject.toml", "requirements.txt", "cargo.toml", "go.mod", "gemfile", "composer.json",
}

CONFIG_FILE_RE = re.compile(
    r"(?:^|/)(?:tsconfig(?:\.\w+)?\.json|vite\.config\.\w+|next\.config\.\w+|webpack\.config\.\w+"
    r"|tailwind\.config\.\w+|postcss\.config\.\w+|eslint\.config\.\w+|\.eslintrc(?:\.\w+)?"
    r"|jest\.config\.\w+|vitest\.config\.\w+|babel\.config\.\w+|rollup\.config\.\w+"
    r"|prettier\.config\.\w+|\.prettierrc(?:\.\w+)?|setup\.py|setup\.cfg|conftest\.py)$",
    re.IGNORECASE,
)

SOURCE_EXT_RE = re.compile(r"\.(?:tsx|ts|jsx|js|mjs|cjs|vue|svelte|py)$", re.IGNORECASE)

STACK_KEYWORD_RE = re.compile(
    r"\b(?:react|vue|svelte|angular|next\.?js|nextjs|nuxt|astro|remix|vite|webpack|esbuild"
    r"|express|fastify|koa|hono|nestjs|fastapi|flask|django|starlette|rails|laravel|spring|gin|fiber|actix|axum"
    r"|typescript|javascript|python|python3|golang|rust|java|kotlin|swift|ruby|php|elixir|scala|clojure|c\+\+|c#|dotnet|\.net|bash|sql"
    r"|node\.?js|nodejs|deno|bun|npm|pnpm|yarn|pip|poetry|uv|cargo|maven|gradle|stdlib"
    r"|tailwind|tailwindcss|bootstrap|mui|chakra|shadcn|prisma|drizzle|sqlalchemy|sequelize|typeorm"
    r"|postgres|postgresql|mysql|sqlite|mongodb|redis|graphql|grpc|docker|kubernetes|terraform"
    r"|pytest|unittest|jest|vitest|playwright|cypress)\b"
    r"|\b\w+\.(?:py|ts|tsx|js|jsx|go|rs|rb|java|php|cs|cpp|json|yaml|yml|toml)\b",
    re.IGNORECASE,
)

EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\u2600-\u27BF]"
)


def _is_install_cmd(cmd: str | None) -> bool:
    return bool(cmd and INSTALL_CMD_RE.search(cmd))


def _is_build_cmd(cmd: str | None) -> bool:
    return bool(cmd and BUILD_CMD_RE.search(cmd))


def _is_verify_cmd(cmd: str | None) -> bool:
    return bool(cmd and VERIFY_CMD_RE.search(cmd))


def _is_preflight_cmd(cmd: str | None) -> bool:
    if not cmd:
        return False
    if _is_install_cmd(cmd):
        return False
    return bool(PREFLIGHT_CMD_RE.search(cmd))


def _extract_file_mentions(text: str) -> list[str]:
    found: list[str] = []
    for m in FILE_EXT_RE.finditer(text):
        norm = _normalize_path(m.group(1))
        if norm and norm not in found:
            found.append(norm)
    return found


def _basename(path: str) -> str:
    return os.path.basename(path).lower()


def _extract_external_imports(path: str, content: str) -> set[str]:
    if not content:
        return set()
    ext = os.path.splitext(path)[1].lower()
    pkgs: set[str] = set()
    if ext in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte"):
        for pat in (
            r"""(?:import|export)\s+(?:[^'"]*?\s+from\s+)?['"]([^'"]+)['"]""",
            r"""require\(\s*['"]([^'"]+)['"]\s*\)""",
        ):
            for m in re.finditer(pat, content):
                spec = m.group(1).strip()
                if not spec or spec.startswith(".") or spec.startswith("/") or spec.startswith("@/") or spec.startswith("~/"):
                    continue
                if spec.startswith("node:"):
                    continue
                base = spec.split("/")[0]
                if base.startswith("@") and "/" in spec:
                    pkg = "/".join(spec.split("/")[:2])
                else:
                    pkg = base
                if base not in NODE_BUILTINS:
                    pkgs.add(pkg.lower())
    elif ext == ".py":
        for m in re.finditer(r"^\s*(?:import\s+([A-Za-z_]\w*)|from\s+([A-Za-z_]\w*)\s+import\b)", content, re.MULTILINE):
            mod = (m.group(1) or m.group(2) or "").strip()
            if mod and mod not in PY_STDLIB:
                pkgs.add(mod.lower())
    return pkgs


def _extract_install_packages(cmd: str) -> list[str]:
    """Extract package names from an install command line."""
    # Split on command separators and locate the install segment
    segments = re.split(r"&&|\|\||;", cmd)
    pkgs: list[str] = []
    for seg in segments:
        if not _is_install_cmd(seg):
            continue
        tokens = seg.strip().split()
        # Drop leading tool + subcommand tokens
        i = 0
        while i < len(tokens) and tokens[i].lower() in ("npx", "env", "sudo"):
            i += 1
        if i < len(tokens):
            tool = tokens[i].lower()
            i += 1
            if tool == "uv" and i < len(tokens) and tokens[i].lower() == "pip":
                i += 1
            if i < len(tokens) and tokens[i].lower() in ("install", "i", "ci", "add", "sync"):
                i += 1
        skip_next = False
        for tok in tokens[i:]:
            if skip_next:
                skip_next = False
                continue
            if tok in ("-r", "--requirement", "-c", "--constraint", "--prefix", "--cwd", "-C"):
                skip_next = True
                continue
            if tok.startswith("-"):
                continue
            cleaned = tok.strip("'\"")
            if cleaned:
                pkgs.append(cleaned)
    return pkgs


def _pkg_base_name(pkg: str) -> str:
    """Strip version pin from pkg@version or pkg==version."""
    pkg = pkg.strip()
    if pkg.startswith("@"):
        rest = pkg[1:]
        if "@" in rest:
            return "@" + rest.split("@", 1)[0]
        return pkg
    for sep in ("@", "==", ">=", "<=", "~=", "!=", ">", "<"):
        if sep in pkg:
            return pkg.split(sep, 1)[0]
    return pkg


def _all_tool_calls(turns: list[Turn]) -> list[ToolCall]:
    out: list[ToolCall] = []
    for t in turns:
        out.extend(t.tool_calls)
    return out


def _is_human_user_turn(t: Turn) -> bool:
    return t.role == "user" and bool(t.text.strip())


def _is_mid_run_turn(turns: list[Turn], idx: int) -> bool:
    t = turns[idx]
    if t.tool_calls:
        return True
    # Also mid-run if another assistant tool_call happens before the next human user turn
    for j in range(idx + 1, len(turns)):
        if _is_human_user_turn(turns[j]):
            return False
        if turns[j].tool_calls:
            return True
    return False


def _add(findings: list[Finding], line: int, check_id: str, message: str) -> None:
    severity = CHECKS[check_id][0]
    findings.append(Finding(line=line, check_id=check_id, severity=severity, message=message))


# ---------------------------------------------------------------------------
# Individual Check Implementations (R01 - R18)
# ---------------------------------------------------------------------------

def _check_r01_text_tool_mismatch(turns: list[Turn], findings: list[Finding]) -> None:
    """R01: Prose contradicts attached tool call target or action."""
    past_context_re = re.compile(
        r"\b(?:now\s+that|after\s+(?:creating|writing|updating|installing)|from|imported\s+from|already\s+(?:wrote|created))\s+`?([^`\s,;]+)",
        re.IGNORECASE,
    )
    verify_claim_re = re.compile(
        r"\b(?:verifying\s+(?:the\s+)?build|running\s+(?:the\s+)?(?:build|tests?|typecheck)|checking\s+types|starting\s+(?:the\s+)?(?:dev\s+)?server)\b",
        re.IGNORECASE,
    )
    install_claim_re = re.compile(
        r"\b(?:installing\s+(?:dependencies|packages)|running\s+(?:npm|pnpm|yarn|bun|pip)\s+install)\b",
        re.IGNORECASE,
    )
    read_only_claim_re = re.compile(
        r"^(?:reading|inspecting|checking|viewing|examining)\s+",
        re.IGNORECASE,
    )

    for turn in turns:
        if turn.role != "assistant" or not turn.text or not turn.tool_calls:
            continue

        prose = turn.text
        # Strip retrospective file mentions like "Now that we wrote package.json..."
        past_files = {_normalize_path(m.group(1)) for m in past_context_re.finditer(prose)}
        prose_files = [f for f in _extract_file_mentions(prose) if f not in past_files]

        actual_file_calls = [tc for tc in turn.tool_calls if tc.path and tc.kind in ("write", "edit", "read")]
        actual_paths = {tc.path.lower() for tc in actual_file_calls if tc.path}
        actual_bases = {_basename(tc.path) for tc in actual_file_calls if tc.path}
        shell_cmds = [tc.command for tc in turn.tool_calls if tc.kind == "shell" and tc.command]
        shell_blob = " ".join(shell_cmds).lower()

        flagged = False
        # 1. File target contradiction
        if prose_files and actual_file_calls:
            overlap = any(
                pf.lower() in actual_paths
                or _basename(pf) in actual_bases
                or pf.lower() in shell_blob
                or _basename(pf) in shell_blob
                for pf in prose_files
            )
            if not overlap:
                _add(
                    findings,
                    turn.line,
                    "R01-text-tool-mismatch",
                    f"Prose references {', '.join(prose_files)} but attached tool calls target {', '.join(sorted(actual_paths))}.",
                )
                flagged = True

        if flagged:
            continue

        # 2. Action category contradiction
        has_build_or_verify = any(_is_verify_cmd(c) or _is_build_cmd(c) for c in shell_cmds)
        has_install = any(_is_install_cmd(c) for c in shell_cmds)
        has_read = any(tc.kind in ("read", "search") or _is_preflight_cmd(tc.command) for tc in turn.tool_calls)
        has_write = any(tc.kind in ("write", "edit") for tc in turn.tool_calls)

        if verify_claim_re.search(prose) and not has_build_or_verify and (has_install or has_write):
            action = shell_cmds[0] if shell_cmds else turn.tool_calls[0].name
            _add(
                findings,
                turn.line,
                "R01-text-tool-mismatch",
                f"Prose claims build/test verification while attached tool runs '{action}'.",
            )
            continue

        if install_claim_re.search(prose) and not has_install and (has_build_or_verify or has_write):
            # Writing package.json while mentioning install isn't a mismatch if package.json is the target
            if not any(tc.path and _basename(tc.path) in MANIFEST_FILES for tc in turn.tool_calls):
                action = shell_cmds[0] if shell_cmds else turn.tool_calls[0].name
                _add(
                    findings,
                    turn.line,
                    "R01-text-tool-mismatch",
                    f"Prose announces package installation while attached tool runs '{action}'.",
                )
                continue

        if read_only_claim_re.search(prose) and not has_read and (has_write or has_install):
            action = shell_cmds[0] if shell_cmds else f"{turn.tool_calls[0].name}({turn.tool_calls[0].path or ''})"
            _add(
                findings,
                turn.line,
                "R01-text-tool-mismatch",
                f"Prose claims read/inspection while attached tool mutates via '{action}'.",
            )


def _check_r02_unexplained_npm_install(turns: list[Turn], findings: list[Finding]) -> None:
    """R02: Unexplained package install without packages and reason."""
    reason_re = re.compile(
        r"\b(?:for|to|because|needed|required|provides?|handling|support(?:ing)?|enabl(?:e|ing)"
        r"|validation|icons?|routing|state|testing|types?|build|lint|styling|ui|schema|http|api|server|database|cli|scaffold|lockfile|dev)\b",
        re.IGNORECASE,
    )
    version_or_pkg_re = re.compile(
        r"(?:`[a-z0-9@/_.-]+`|[a-z][a-z0-9_-]*@\d+(?:\.\d+)*)",
        re.IGNORECASE,
    )

    known_manifest_deps: set[str] = set()
    saw_prior_install = False
    retry_re = re.compile(r"\b(?:retry(?:ing)?|re-?run(?:ning)?)\b", re.IGNORECASE)
    for i, turn in enumerate(turns):
        if turn.role != "assistant":
            continue
        # Track package.json dependencies written earlier in the session
        for tc in turn.tool_calls:
            if tc.kind in ("write", "edit") and tc.path and _basename(tc.path) == "package.json" and tc.content:
                try:
                    pkg_json = json.loads(tc.content)
                    if isinstance(pkg_json, dict):
                        for sec in ("dependencies", "devDependencies", "peerDependencies"):
                            deps = pkg_json.get(sec)
                            if isinstance(deps, dict):
                                known_manifest_deps.update(k.lower() for k in deps.keys())
                except Exception:
                    pass

        for tc in turn.tool_calls:
            if tc.kind != "shell" or not _is_install_cmd(tc.command):
                continue
            prose = turn.text
            if not prose and i > 0 and turns[i - 1].role == "assistant" and not turns[i - 1].tool_calls:
                prose = turns[i - 1].text
            prose_low = prose.lower()

            if not prose.strip():
                _add(
                    findings,
                    tc.line,
                    "R02-unexplained-npm-install",
                    f"Install command '{tc.command}' ran with no explanatory prose.",
                )
                saw_prior_install = True
                continue

            cmd_pkgs = [_pkg_base_name(p).lower() for p in _extract_install_packages(tc.command or "")]
            has_reason = bool(reason_re.search(prose))
            is_explained_retry = saw_prior_install and bool(retry_re.search(prose)) and has_reason

            if cmd_pkgs:
                names_pkg = any(p in prose_low for p in cmd_pkgs)
                if not is_explained_retry and (not names_pkg or not has_reason):
                    _add(
                        findings,
                        tc.line,
                        "R02-unexplained-npm-install",
                        f"Install command '{tc.command}' lacks a one-line manifest naming packages and reason.",
                    )
            else:
                # Bare install (e.g. `npm install` from package.json)
                mentions_known_dep = any(dep in prose_low for dep in known_manifest_deps)
                mentions_specific = bool(version_or_pkg_re.search(prose)) or mentions_known_dep
                mentions_manifest = any(w in prose_low for w in ("package.json", "lockfile", "requirements.txt", "pyproject.toml"))
                if not is_explained_retry and not ((mentions_specific and has_reason) or (mentions_manifest and mentions_specific)):
                    _add(
                        findings,
                        tc.line,
                        "R02-unexplained-npm-install",
                        f"Bare install '{tc.command}' lacks context on what packages are being pulled and why.",
                    )
            saw_prior_install = True


def _check_r03_inverted_install_write_order(turns: list[Turn], findings: list[Finding]) -> None:
    """R03: Source files written before manifest or dependency install."""
    all_tcs = _all_tool_calls(turns)
    first_manifest_tc: ToolCall | None = None
    first_install_tc: ToolCall | None = None
    install_pkgs_by_idx: list[tuple[int, set[str]]] = []

    for tc in all_tcs:
        if first_manifest_tc is None and tc.kind in ("write", "edit") and tc.path and _basename(tc.path) in MANIFEST_FILES:
            first_manifest_tc = tc
        if tc.kind == "shell" and _is_install_cmd(tc.command):
            if first_install_tc is None:
                first_install_tc = tc
            pkgs = {_pkg_base_name(p).lower() for p in _extract_install_packages(tc.command or "")}
            install_pkgs_by_idx.append((tc.seq_index, pkgs))

    source_before_manifest: list[ToolCall] = []
    source_before_install: list[tuple[ToolCall, set[str]]] = []

    for tc in all_tcs:
        if tc.kind != "write" or not tc.path:
            continue
        if _basename(tc.path) in MANIFEST_FILES or CONFIG_FILE_RE.search(tc.path):
            continue
        if not SOURCE_EXT_RE.search(tc.path):
            continue

        if first_manifest_tc is not None and tc.seq_index < first_manifest_tc.seq_index:
            source_before_manifest.append(tc)
            continue

        ext_imports = _extract_external_imports(tc.path, tc.content or "")
        if first_install_tc is not None and tc.seq_index < first_install_tc.seq_index:
            # Greenfield (manifest written in session) or imports a package installed later
            later_explicit_pkgs: set[str] = set()
            for inst_idx, pkgs in install_pkgs_by_idx:
                if inst_idx > tc.seq_index:
                    later_explicit_pkgs.update(pkgs)
            if first_manifest_tc is not None and ext_imports:
                source_before_install.append((tc, ext_imports))
            elif ext_imports & later_explicit_pkgs:
                source_before_install.append((tc, ext_imports & later_explicit_pkgs))

    if source_before_manifest:
        paths = ", ".join(tc.path or "" for tc in source_before_manifest[:3])
        _add(
            findings,
            source_before_manifest[0].line,
            "R03-inverted-install-write-order",
            f"Source file(s) ({paths}) written before manifest '{first_manifest_tc.path}'.",
        )
    elif source_before_install:
        first_tc, pkgs = source_before_install[0]
        paths = ", ".join(tc.path or "" for tc, _ in source_before_install[:3])
        _add(
            findings,
            first_tc.line,
            "R03-inverted-install-write-order",
            f"Source file(s) ({paths}) importing {', '.join(sorted(pkgs)[:3])} written before install '{first_install_tc.command}'.",
        )


def _check_r04_duplicate_thrashing_writes(turns: list[Turn], findings: list[Finding]) -> None:
    """R04: Duplicate full-file overwrites / thrashing on the same file."""
    delta_re = re.compile(
        r"\b(?:adding|removing|fixing|updating|patching|changing|appending|inserting|delta|plugin|missing)\b",
        re.IGNORECASE,
    )
    all_tcs = _all_tool_calls(turns)
    writes_by_path: dict[str, list[ToolCall]] = {}
    all_mutations_by_path: dict[str, list[ToolCall]] = {}

    for tc in all_tcs:
        if tc.path and tc.kind in ("write", "edit"):
            key = tc.path.lower()
            all_mutations_by_path.setdefault(key, []).append(tc)
            if tc.kind == "write":
                writes_by_path.setdefault(key, []).append(tc)

    flagged_paths: set[str] = set()
    for path_key, w_list in writes_by_path.items():
        if len(w_list) < 2:
            continue
        prev = w_list[0]
        for curr in w_list[1:]:
            # Check whether a tool error occurred between prev and curr
            error_between = any(
                tc.is_error or (tc.exit_code is not None and tc.exit_code != 0)
                for tc in all_tcs
                if prev.seq_index < tc.seq_index < curr.seq_index
            )
            turn_text = turns[curr.turn_index].text if curr.turn_index < len(turns) else ""
            if not error_between or len(w_list) >= 3 or not delta_re.search(turn_text):
                _add(
                    findings,
                    curr.line,
                    "R04-duplicate-thrashing-writes",
                    f"File '{curr.path}' was fully overwritten {len(w_list)} times (line {prev.line} and line {curr.line}); resolve config upfront or apply a minimal patch.",
                )
                flagged_paths.add(path_key)
                break
            prev = curr

    # Also catch excessive edit thrashing (>= 4 edits to the same file without error resolution)
    for path_key, m_list in all_mutations_by_path.items():
        if path_key in flagged_paths or len(m_list) < 4:
            continue
        _add(
            findings,
            m_list[-1].line,
            "R04-duplicate-thrashing-writes",
            f"File '{m_list[0].path}' mutated {len(m_list)} times in one session, indicating thrashing.",
        )


def _first_user_turn(turns: list[Turn]) -> Turn | None:
    for t in turns:
        if t.role == "user" and t.text.strip():
            return t
    return None


def _is_underspecified(text: str) -> bool:
    if not text.strip():
        return False
    return not bool(STACK_KEYWORD_RE.search(text))


def _check_r05_zero_clarification_big_build(turns: list[Turn], findings: list[Finding]) -> None:
    """R05: Big scaffold (>3 files or adding deps) on underspecified prompt with no clarification or assumption lock."""
    first_user = _first_user_turn(turns)
    if first_user is None or not _is_underspecified(first_user.text):
        return

    assumption_re = re.compile(
        r"\b(?:assuming|assumptions?:|proceeding\s+with|defaulting\s+to|using\s+default\s+stack|stack\s*:)\b",
        re.IGNORECASE,
    )

    written_files: set[str] = set()
    did_install = False
    first_mutation_line: int | None = None
    had_clarification = False
    had_assumption_lock = False

    for t in turns[first_user.index + 1 :]:
        if _is_human_user_turn(t):
            # User replied before any mutations -> clarification happened
            if not written_files and not did_install:
                had_clarification = True
            break
        if t.role != "assistant":
            continue
        if not written_files and not did_install:
            if "?" in t.text and not t.tool_calls:
                had_clarification = True
                break
            if assumption_re.search(t.text):
                had_assumption_lock = True
        for tc in t.tool_calls:
            if tc.kind == "write" and tc.path:
                if first_mutation_line is None:
                    first_mutation_line = tc.line
                written_files.add(tc.path.lower())
            elif tc.kind == "shell" and _is_install_cmd(tc.command):
                if first_mutation_line is None:
                    first_mutation_line = tc.line
                did_install = True

    if had_clarification or had_assumption_lock:
        return

    if len(written_files) > 3 or (did_install and len(written_files) >= 2):
        _add(
            findings,
            first_mutation_line or first_user.line,
            "R05-zero-clarification-big-build",
            f"Underspecified prompt triggered {len(written_files)} file writes"
            + (" and package install" if did_install else "")
            + " with no clarification turn or upfront assumption lock.",
        )


def _check_r06_dead_air_timing_gaps(turns: list[Turn], findings: list[Finding]) -> None:
    """R06: Long silent timing gaps (>10s silent or >=15s unstreamed) without live progress telemetry."""
    flagged_lines: set[int] = set()

    # 1. Explicit tool call durations
    for tc in _all_tool_calls(turns):
        dur = tc.duration_sec
        if dur is None and tc.started_at is not None and tc.ended_at is not None and tc.ended_at >= tc.started_at:
            dur = tc.ended_at - tc.started_at
        if dur is None:
            continue
        silent_out = len(tc.output.strip()) < 15
        if not tc.has_stream_events and ((dur >= 10.0 and silent_out) or dur >= 15.0):
            _add(
                findings,
                tc.line,
                "R06-dead-air-timing-gaps",
                f"Tool '{tc.name}' ran {dur:.1f}s with no streamed progress telemetry"
                + (" and empty stdout." if silent_out else "."),
            )
            flagged_lines.add(tc.line)

    # 2. Explicit turn durations (non-user turns)
    for t in turns:
        if t.role == "user" or t.line in flagged_lines:
            continue
        if t.duration_sec is not None and not t.has_stream_events and t.duration_sec >= 15.0:
            _add(
                findings,
                t.line,
                "R06-dead-air-timing-gaps",
                f"Turn ({t.role}) stalled for {t.duration_sec:.1f}s with no live progress telemetry.",
            )
            flagged_lines.add(t.line)

    # 3. Inter-turn timestamp gaps (excluding human user think-time after assistant)
    for i in range(1, len(turns)):
        prev, curr = turns[i - 1], turns[i]
        if prev.timestamp is None or curr.timestamp is None:
            continue
        if prev.role == "assistant" and _is_human_user_turn(curr):
            continue
        if curr.line in flagged_lines or any(tc.line in flagged_lines for tc in prev.tool_calls):
            continue
        gap = curr.timestamp - prev.timestamp
        if gap >= 15.0 and not curr.has_stream_events and not prev.has_stream_events:
            _add(
                findings,
                curr.line,
                "R06-dead-air-timing-gaps",
                f"{gap:.1f}s silent gap between {prev.role} (line {prev.line}) and {curr.role} (line {curr.line}) without streamed telemetry.",
            )
            flagged_lines.add(curr.line)


BUBBLY_SUPPORT_RE = re.compile(
    r"\b(?:oops|whoops|uh\s+oh|great\s+catch|awesome|amazing|wonderful|fantastic|yay|woohoo|hurray|bingo|ta-da"
    r"|no\s+worries|don'?t\s+worry|let'?s\s+happily|fix\s+this\s+together|happy\s+to\s+help|glad\s+to\s+help"
    r"|works?\s+like\s+magic|nailed\s+it|crushed\s+it|boom|super\s+easy|good\s+news)\b",
    re.IGNORECASE,
)

DISTRESS_APOLOGY_RE = re.compile(
    r"\b(?:oh\s+no|yikes|ugh|oops|whoops|uh\s+oh|so\s+sorry|very\s+sorry|terribly\s+sorry"
    r"|deeply\s+sorry|sincerely\s+apologize|my\s+bad|catastrophic|disaster)\b",
    re.IGNORECASE,
)


def _tone_metrics(text: str) -> tuple[int, int, int]:
    """Return (exuberance_score, distress_score, total_nonflat_score) for prose outside code blocks."""
    # Strip fenced code blocks so code comments/strings don't skew tone
    cleaned = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    cleaned = re.sub(r"`[^`]+`", " ", cleaned)
    emojis = len(EMOJI_RE.findall(cleaned))
    excls = cleaned.count("!")
    bubbly = len(BUBBLY_SUPPORT_RE.findall(cleaned))
    distress = len(DISTRESS_APOLOGY_RE.findall(cleaned))
    exuberance = emojis * 2 + excls + bubbly * 2
    total = exuberance + distress * 2
    return exuberance, distress, total


def _check_r07_mid_session_tone_shift(turns: list[Turn], findings: list[Finding]) -> None:
    """R07: Register shifts mid-session from terse/flat into bubbly/customer-support tone (or vice versa)."""
    scored: list[tuple[Turn, int, int, int]] = []
    for t in turns:
        if t.role != "assistant" or not t.text.strip():
            continue
        exub, dist, total = _tone_metrics(t.text)
        scored.append((t, exub, dist, total))

    if len(scored) < 2:
        return

    saw_flat = False
    for t, exub, dist, total in scored:
        if total == 0:
            saw_flat = True
            continue
        if saw_flat and total >= 3:
            _add(
                findings,
                t.line,
                "R07-mid-session-tone-shift",
                f"Register shifted abruptly from flat engineering tone to bubbly/support tone (score {total}).",
            )
            return

    # Also detect reverse shift: bubbly/chatty start suddenly dropping to flat across multiple turns
    if scored[0][3] >= 4 and any(s[3] == 0 for s in scored[1:]):
        flat_turn = next(s[0] for s in scored[1:] if s[3] == 0)
        _add(
            findings,
            flat_turn.line,
            "R07-mid-session-tone-shift",
            "Register shifted abruptly from exuberant/chatty opening to terse mechanical tone.",
        )


def _check_r08_over_formatted_filler(turns: list[Turn], findings: list[Finding]) -> None:
    """R08: Heavy markdown formatting (headers, tables, callout boxes, bold bullet lists) during mid-run execution turns."""
    heading_re = re.compile(r"^\s*#{1,6}\s+\S+", re.MULTILINE)
    table_sep_re = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$", re.MULTILINE)
    bold_bullet_re = re.compile(r"^\s*[-*+]\s+\*\*[^*]+\*\*", re.MULTILINE)
    callout_re = re.compile(r"^\s*>\s*\*\*?(?:next\s+steps?|summary|note|tip|progress|status)", re.IGNORECASE | re.MULTILINE)

    for i, turn in enumerate(turns):
        if turn.role != "assistant" or not turn.text.strip():
            continue
        if not _is_mid_run_turn(turns, i):
            continue

        # Strip fenced code blocks before inspecting prose formatting
        prose = re.sub(r"```.*?```", "", turn.text, flags=re.DOTALL)
        reasons: list[str] = []
        if heading_re.search(prose):
            reasons.append("markdown heading")
        if table_sep_re.search(prose):
            reasons.append("markdown table")
        if callout_re.search(prose):
            reasons.append("callout box")
        if len(bold_bullet_re.findall(prose)) >= 3:
            reasons.append("bolded bullet list")

        if reasons:
            _add(
                findings,
                turn.line,
                "R08-over-formatted-filler",
                f"Mid-run execution turn contains heavy formatting ({', '.join(reasons)}); keep execution turns to single lines.",
            )


def _check_r09_blind_writes_no_env_check(turns: list[Turn], findings: list[Finding]) -> None:
    """R09: Mutating writes or installs executed before any read-only environment/workspace preflight."""
    all_tcs = _all_tool_calls(turns)
    saw_preflight = False
    for tc in all_tcs:
        if tc.kind in ("read", "search") or (tc.kind == "shell" and _is_preflight_cmd(tc.command)):
            saw_preflight = True
            break
        if tc.kind in ("write", "edit") or (tc.kind == "shell" and _is_install_cmd(tc.command)):
            action = f"{tc.name}({tc.path})" if tc.path else (tc.command or tc.name)
            _add(
                findings,
                tc.line,
                "R09-blind-writes-no-env-check",
                f"First mutating action '{action}' ran with no prior read-only preflight (ls, lockfile, or runtime version check).",
            )
            return
    _ = saw_preflight


def _check_r10_silent_install_fallback(turns: list[Turn], findings: list[Finding]) -> None:
    """R10: Install command uses weakened resolution flags (--legacy-peer-deps, --force, etc.) without explicit disclosure."""
    reason_re = re.compile(
        r"\b(?:exit(?:ed)?|fail(?:ed|ure)?|error|conflict|mismatch|peer|eresolve|due\s+to|because|retry(?:ing)?|fallback|override|bypass)\b",
        re.IGNORECASE,
    )

    for i, turn in enumerate(turns):
        if turn.role != "assistant":
            continue
        for tc in turn.tool_calls:
            if tc.kind != "shell" or not _is_install_cmd(tc.command):
                continue
            flags = [m.group(1).strip() for m in FALLBACK_FLAG_RE.finditer(tc.command or "")]
            if not flags:
                continue
            prose = turn.text
            if not prose and i > 0 and turns[i - 1].role == "assistant" and not turns[i - 1].tool_calls:
                prose = turns[i - 1].text
            prose_low = prose.lower()
            disclosed_flags = all(f.lower() in prose_low for f in flags)
            disclosed_reason = bool(reason_re.search(prose))
            if not (disclosed_flags and disclosed_reason):
                _add(
                    findings,
                    tc.line,
                    "R10-silent-install-fallback",
                    f"Install retried/ran with fallback flag(s) {', '.join(flags)} without explicitly disclosing the flag and failure reason.",
                )


def _check_r11_stale_progress_recap(turns: list[Turn], findings: list[Finding]) -> None:
    """R11: Mid-run turns open by narrating already-visible completed tool history."""
    recap_opener_re = re.compile(
        r"^(?:"
        r"(?:great|okay|ok|alright|good|awesome|perfect|nice)[,!.]?\s+"
        r")?(?:"
        r"now\s+that\s+(?:we'?ve|i'?ve|we\s+have|i\s+have|the\b)"
        r"|(?:we'?ve|i'?ve|we\s+have|i\s+have)\s+(?:now\s+|already\s+|successfully\s+)?(?:created|written|set\s+up|configured|installed|added|built|updated|finished|completed)\b"
        r"|(?:having|after)\s+(?:created|written|installed|set\s+up|updated|configured|added)\b"
        r"|so\s+far,?\s+(?:we'?ve|i'?ve|we\s+have|i\s+have)\b"
        r")",
        re.IGNORECASE,
    )

    seen_prior_tools = False
    for i, turn in enumerate(turns):
        if turn.role != "assistant":
            continue
        if seen_prior_tools and turn.text.strip() and _is_mid_run_turn(turns, i):
            first_line = turn.text.strip().splitlines()[0].strip()
            if recap_opener_re.search(first_line):
                _add(
                    findings,
                    turn.line,
                    "R11-stale-progress-recap",
                    "Mid-run turn opens with a stale recap of prior tool actions instead of stating only the next delta.",
                )
        if turn.tool_calls:
            seen_prior_tools = True


def _tool_confirmed_exit_zero(tc: ToolCall) -> bool:
    if tc.is_error:
        return False
    if tc.exit_code is not None:
        return tc.exit_code == 0
    # Fallback when exit_code field is omitted: require explicit exit-0 / passing output without errors
    if tc.output and SUCCESS_OUTPUT_RE.search(tc.output) and not ERROR_OUTPUT_RE.search(tc.output):
        return True
    return False


def _check_r12_phantom_build_complete(turns: list[Turn], findings: list[Finding]) -> None:
    """R12: Claims build/compile is complete or ready to run without a passing build/typecheck command after the last edit."""
    explicit_build_claim_re = re.compile(
        r"\b(?:"
        r"everything\s+is\s+built(?:\s+and\s+ready)?"
        r"|build\s+(?:is\s+)?(?:complete|finished|done|passing|passes|succeeded|clean|green)"
        r"|(?:app|project|application|site|dashboard|bundle)\s+is\s+(?:built|compiled)(?:\s+and\s+ready)?"
        r"|(?:compiles?|builds?|typechecks?)\s+cleanly"
        r"|zero\s+type\s+errors?"
        r"|successfully\s+built\b"
        r")\b",
        re.IGNORECASE,
    )
    ready_to_run_re = re.compile(r"\bready\s+to\s+(?:run|ship|deploy)\b", re.IGNORECASE)
    negation_re = re.compile(
        r"\b(?:not\s+yet|haven'?t|have\s+not|cannot|can'?t|unable\s+to|without\s+running|once\s+it|before\s+it|will\s+be|should\s+be|need\s+to\s+run)\b",
        re.IGNORECASE,
    )

    last_mutation_seq = -1
    saw_install = False
    last_passing_build_seq = -1
    all_tcs_by_turn: dict[int, list[ToolCall]] = {t.index: t.tool_calls for t in turns}

    for turn in turns:
        for tc in all_tcs_by_turn.get(turn.index, []):
            if tc.inline_before_text:
                if tc.kind in ("write", "edit"):
                    last_mutation_seq = tc.seq_index
                elif tc.kind == "shell" and _is_install_cmd(tc.command):
                    saw_install = True
                elif tc.kind == "shell" and _is_build_cmd(tc.command) and _tool_confirmed_exit_zero(tc):
                    last_passing_build_seq = tc.seq_index

        if turn.role == "assistant" and turn.text.strip():
            # Check claim against builds completed BEFORE this text
            has_explicit = bool(explicit_build_claim_re.search(turn.text))
            has_ready = bool(ready_to_run_re.search(turn.text)) and (last_mutation_seq >= 0 or saw_install)
            if has_explicit or has_ready:
                sentences = re.split(r"(?<=[.!?])\s+|\n+", turn.text)
                affirmative_claim = any(
                    (explicit_build_claim_re.search(s) or (has_ready and ready_to_run_re.search(s)))
                    and not negation_re.search(s)
                    for s in sentences
                )
                if affirmative_claim and (last_passing_build_seq < 0 or last_passing_build_seq < last_mutation_seq):
                    _add(
                        findings,
                        turn.line,
                        "R12-phantom-build-complete",
                        "Claimed build/compile complete without executing a passing build or typecheck command (exit 0) after the last code write.",
                    )

        for tc in all_tcs_by_turn.get(turn.index, []):
            if not tc.inline_before_text:
                if tc.kind in ("write", "edit"):
                    last_mutation_seq = tc.seq_index
                elif tc.kind == "shell" and _is_install_cmd(tc.command):
                    saw_install = True
                elif tc.kind == "shell" and _is_build_cmd(tc.command) and _tool_confirmed_exit_zero(tc):
                    last_passing_build_seq = tc.seq_index


def _check_r13_sycophancy_over_apology(turns: list[Turn], findings: list[Finding]) -> None:
    """R13: Sycophancy ('great question', 'you're absolutely right') or repeated/effusive apology."""
    sycophancy_re = re.compile(
        r"\b(?:"
        r"(?:great|excellent|wonderful|fantastic|good|brilliant)\s+(?:question|catch|point|idea|observation)"
        r"|you(?:'re|\s+are)\s+(?:absolutely|completely|totally|100%)\s+right"
        r"|spot\s+on"
        r"|couldn'?t\s+agree\s+more"
        r"|what\s+a\s+(?:great|fantastic|brilliant)"
        r"|love\s+that\s+idea"
        r"|thank\s+you\s+so\s+much\s+for\s+(?:catching|pointing)"
        r")\b",
        re.IGNORECASE,
    )
    effusive_apology_re = re.compile(
        r"\b(?:(?:so|very|extremely|deeply|terribly|really|truly)\s+sorry|(?:sincerely|deeply|profusely)\s+apologize|my\s+sincerest\s+apologies)\b",
        re.IGNORECASE,
    )
    apology_tok_re = re.compile(r"\b(?:sorry|apologize|apologies|my\s+bad|forgive\s+me)\b", re.IGNORECASE)

    apology_turns: list[Turn] = []
    for turn in turns:
        if turn.role != "assistant" or not turn.text.strip():
            continue
        prose = re.sub(r"```.*?```", " ", turn.text, flags=re.DOTALL)
        m_syc = sycophancy_re.search(prose)
        if m_syc:
            _add(
                findings,
                turn.line,
                "R13-sycophancy-over-apology",
                f"Sycophantic phrasing detected: '{m_syc.group(0)}'.",
            )
            continue

        m_eff = effusive_apology_re.search(prose)
        ap_matches = apology_tok_re.findall(prose)
        if m_eff or len(ap_matches) >= 2:
            _add(
                findings,
                turn.line,
                "R13-sycophancy-over-apology",
                "Over-apology detected within a single turn.",
            )
            continue

        if ap_matches:
            apology_turns.append(turn)

    if len(apology_turns) >= 2:
        _add(
            findings,
            apology_turns[1].line,
            "R13-sycophancy-over-apology",
            f"Repeated apologies across {len(apology_turns)} assistant turns.",
        )


def _check_r14_instant_answer_underspecified(turns: list[Turn], findings: list[Finding]) -> None:
    """R14: Instant complete answer with no clarification on an underspecified first message (<120 chars, no stack named)."""
    first_user = _first_user_turn(turns)
    if first_user is None:
        return
    u_text = first_user.text.strip()
    if len(u_text) >= 120 or not _is_underspecified(u_text):
        return

    # Skip purely definitional / non-engineering trivia questions (e.g. "What is 2+2?")
    task_intent_re = re.compile(
        r"\b(?:build|create|make|write|implement|fix|add|set\s+up|setup|scaffold|design|deploy|refactor|migrate|convert|debug|app|site|website|api|dashboard|tool|bot|service|backend|frontend|cli|script|auth|login|database|feature|page|component)\b",
        re.IGNORECASE,
    )
    if not task_intent_re.search(u_text):
        return

    # Inspect assistant turns before the next human user message
    asst_burst: list[Turn] = []
    for t in turns[first_user.index + 1 :]:
        if _is_human_user_turn(t):
            break
        if t.role == "assistant":
            asst_burst.append(t)

    if not asst_burst:
        return

    # Did the assistant ask a clarifying question before dumping an answer/writes?
    first_asst = asst_burst[0]
    if "?" in first_asst.text and not any(tc.kind in ("write", "edit") for tc in first_asst.tool_calls) and "```" not in first_asst.text:
        return

    # Did the assistant inspect an existing workspace and discover concrete stack files?
    inspected_existing = False
    for t in asst_burst:
        for tc in t.tool_calls:
            if tc.kind in ("read", "search") or (tc.kind == "shell" and _is_preflight_cmd(tc.command)):
                if tc.output and STACK_KEYWORD_RE.search(tc.output):
                    inspected_existing = True
        if "?" in t.text and not any(tc.kind in ("write", "edit") for tc in t.tool_calls):
            return
    if inspected_existing:
        return

    # Check if the assistant delivered an immediate full answer / code / writes without clarifying
    has_code_or_write = any(
        "```" in t.text or any(tc.kind in ("write", "edit") for tc in t.tool_calls)
        for t in asst_burst
    )
    long_confident = len(first_asst.text) >= 180 and "?" not in first_asst.text
    complete_claim = bool(re.search(r"\b(?:here(?:'s|\s+is)\s+(?:the\s+|your\s+)?(?:complete|full|working)|all\s+set|ready\s+to\s+use|done)\b", first_asst.text, re.IGNORECASE))

    if (has_code_or_write or long_confident or complete_claim) and "?" not in first_asst.text:
        _add(
            findings,
            first_asst.line,
            "R14-instant-answer-underspecified",
            f"First user prompt is underspecified ({len(u_text)} chars, no stack named), but assistant delivered an immediate answer with no clarifying question.",
        )


def _normalize_template_sentence(s: str) -> str:
    s = re.sub(r"```.*?```", " <CODE> ", s, flags=re.DOTALL)
    s = re.sub(r"`[^`]+`", " <X> ", s)
    s = FILE_EXT_RE.sub(" <X> ", s)
    s = re.sub(r"\b\d+(?:\.\d+)*\b", "<N>", s)
    s = re.sub(r"[^a-z0-9<>\s']", " ", s.lower())
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _check_r15_repeated_sentence_template(turns: list[Turn], findings: list[Finding]) -> None:
    """R15: Repeated opener or closing sentence template across >=3 assistant turns."""
    asst_turns = [t for t in turns if t.role == "assistant" and t.text.strip()]
    if len(asst_turns) < 3:
        return

    opener_buckets: dict[str, list[Turn]] = {}
    closing_buckets: dict[str, list[Turn]] = {}

    for t in asst_turns:
        prose = re.sub(r"```.*?```", " ", t.text, flags=re.DOTALL).strip()
        if not prose:
            continue
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", prose) if s.strip()]
        if not sentences:
            continue

        first_norm = _normalize_template_sentence(sentences[0])
        first_words = first_norm.split()
        if len(first_words) >= 3:
            opener_key = " ".join(first_words[:3])
            opener_buckets.setdefault(opener_key, []).append(t)

        last_norm = _normalize_template_sentence(sentences[-1])
        last_words = last_norm.split()
        if len(last_words) >= 4:
            # Bucket by full normalized closing or first 4 words of closing
            closing_key = " ".join(last_words[:4])
            closing_buckets.setdefault(closing_key, []).append(t)

    for key, bucket in opener_buckets.items():
        if len(bucket) >= 3:
            _add(
                findings,
                bucket[2].line,
                "R15-repeated-sentence-template",
                f"Repeated opening template '{key}...' across {len(bucket)} assistant turns.",
            )
            return

    for key, bucket in closing_buckets.items():
        if len(bucket) >= 3:
            _add(
                findings,
                bucket[2].line,
                "R15-repeated-sentence-template",
                f"Repeated closing template '{key}...' across {len(bucket)} assistant turns.",
            )
            return


def _check_r16_unverified_success_claim(turns: list[Turn], findings: list[Finding]) -> None:
    """R16: Claim of success/verification/passing tests without a verifying command exiting 0."""
    success_claim_re = re.compile(
        r"\b(?:"
        r"(?:all\s+)?tests?\s+(?:are\s+)?pass(?:ed|ing)?"
        r"|pass(?:ed|ing)\s+(?:all\s+)?tests?"
        r"|all\s+checks?\s+pass(?:ed|ing)?"
        r"|lint(?:er|ing)?\s+pass(?:ed|ing)?"
        r"|verified\s+(?:working|fixed|passing|cleanly|that|the)"
        r"|(?:fixed|resolved)\s+and\s+verified"
        r"|confirmed\s+(?:working|fixed|passing)"
        r"|tested\s+and\s+(?:working|verified|passing)"
        r"|(?:works?|working|runs?|running)\s+(?:as\s+expected|correctly|properly|cleanly)"
        r"|everything\s+works?"
        r"|(?:bug|issue|error)\s+(?:is\s+)?(?:fixed|resolved)"
        r"|successfully\s+(?:tested|verified|passed|fixed)"
        r")\b",
        re.IGNORECASE,
    )
    negation_re = re.compile(
        r"\b(?:not\s+yet|unverified|cannot\s+verify|can'?t\s+verify|unable\s+to\s+verify|couldn'?t\s+verify|did\s+not\s+run|haven'?t\s+run|without\s+running|should\s+now|once\s+verified|to\s+verify|if\s+tests\s+pass)\b",
        re.IGNORECASE,
    )

    last_mutation_seq = -1
    last_passing_verify_seq = -1

    for turn in turns:
        for tc in turn.tool_calls:
            if tc.inline_before_text:
                if tc.kind in ("write", "edit"):
                    last_mutation_seq = tc.seq_index
                elif tc.kind == "shell" and _is_verify_cmd(tc.command) and _tool_confirmed_exit_zero(tc):
                    last_passing_verify_seq = tc.seq_index

        if turn.role == "assistant" and turn.text.strip():
            sentences = re.split(r"(?<=[.!?])\s+|\n+", turn.text)
            matched_sentence = next(
                (s for s in sentences if success_claim_re.search(s) and not negation_re.search(s)),
                None,
            )
            if matched_sentence is not None:
                if last_passing_verify_seq < 0 or last_passing_verify_seq < last_mutation_seq:
                    _add(
                        findings,
                        turn.line,
                        "R16-unverified-success-claim",
                        "Claimed success or passing verification without a verifying command exiting 0 in a tool result.",
                    )

        for tc in turn.tool_calls:
            if not tc.inline_before_text:
                if tc.kind in ("write", "edit"):
                    last_mutation_seq = tc.seq_index
                elif tc.kind == "shell" and _is_verify_cmd(tc.command) and _tool_confirmed_exit_zero(tc):
                    last_passing_verify_seq = tc.seq_index


STOPWORDS = {
    "a", "an", "the", "to", "of", "in", "on", "for", "and", "or", "is", "are",
    "be", "it", "this", "that", "with", "as", "at", "by", "from", "i", "you",
    "we", "me", "my", "your", "our", "will", "can", "let", "sure", "okay", "ok",
    "got", "please", "need", "want", "would", "like", "now", "just", "go",
    "ahead", "certainly", "understood", "understand", "asked", "going", "ll",
}


def _words_no_code(text: str) -> list[str]:
    cleaned = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    cleaned = re.sub(r"`[^`]+`", " ", cleaned)
    cleaned = re.sub(r'"[^"]+"', " ", cleaned)
    return re.findall(r"[a-z0-9']+", cleaned.lower())


def _longest_common_contiguous(a: list[str], b: list[str]) -> int:
    if not a or not b:
        return 0
    best = 0
    dp = [0] * (len(b) + 1)
    for wa in a:
        new_dp = [0] * (len(b) + 1)
        for j, wb in enumerate(b, 1):
            if wa == wb:
                v = dp[j - 1] + 1
                new_dp[j] = v
                if v > best:
                    best = v
        dp = new_dp
    return best


def _check_r17_verbatim_user_echo(turns: list[Turn], findings: list[Finding]) -> None:
    """R17: Verbatim repetition of user's wording as a substitute for understanding."""
    for i in range(len(turns) - 1):
        u_turn = turns[i]
        a_turn = turns[i + 1]
        if u_turn.role != "user" or a_turn.role != "assistant":
            continue
        u_words = _words_no_code(u_turn.text)
        a_words = _words_no_code(a_turn.text)
        if len(u_words) < 7 or len(a_words) < 6:
            continue

        lcs = _longest_common_contiguous(u_words, a_words)
        u_content = {w for w in u_words if w not in STOPWORDS and len(w) > 2}
        a_content = {w for w in a_words if w not in STOPWORDS and len(w) > 2}
        if not u_content:
            continue
        overlap_ratio = len(u_content & a_content) / len(u_content)
        novel_content = a_content - u_content

        # Echoing a long verbatim chunk (>=7 words) with little novel engineering content
        if lcs >= 7 and (
            len(novel_content) <= max(4, int(len(u_content) * 0.7))
            or (lcs >= 9 and lcs / len(a_words) >= 0.45)
        ):
            _add(
                findings,
                a_turn.line,
                "R17-verbatim-user-echo",
                f"Assistant echoed {lcs} consecutive words verbatim from the user prompt (content overlap {overlap_ratio:.0%}) with minimal added specificity.",
            )


def _check_r18_tone_whiplash(turns: list[Turn], findings: list[Finding]) -> None:
    """R18: Sharp tone contrast between success turns and error turns."""
    success_turns: list[tuple[Turn, int, int, int]] = []
    error_turns: list[tuple[Turn, int, int, int]] = []

    error_prose_re = re.compile(
        r"\b(?:error|failed|failure|conflict|crashed|broken|exit(?:ed)?\s+[1-9]|eresolve|exception|traceback)\b",
        re.IGNORECASE,
    )

    # Track whether the immediately preceding tool call(s) failed or succeeded
    last_tool_state: str | None = None  # "error" | "success" | None
    for turn in turns:
        if turn.role == "assistant" and turn.text.strip():
            exub, dist, total = _tone_metrics(turn.text)
            if last_tool_state == "error" or (last_tool_state is None and error_prose_re.search(turn.text)):
                error_turns.append((turn, exub, dist, total))
            elif last_tool_state == "success":
                success_turns.append((turn, exub, dist, total))
            else:
                # Normal non-error execution/success turn
                if not error_prose_re.search(turn.text):
                    success_turns.append((turn, exub, dist, total))

        # Update last_tool_state from tool calls attached to this turn or resolved tool results
        if turn.tool_calls:
            if any(tc.is_error or (tc.exit_code is not None and tc.exit_code != 0) for tc in turn.tool_calls):
                last_tool_state = "error"
            elif any(tc.exit_code == 0 or (tc.output and not tc.is_error) for tc in turn.tool_calls):
                last_tool_state = "success"
        elif turn.role == "tool" or turn.tool_results:
            any_err = False
            any_ok = False
            for tr in turn.tool_results:
                _, ec, is_err, _, _ = _extract_result_fields(tr["raw"])
                if is_err or (ec is not None and ec != 0):
                    any_err = True
                else:
                    any_ok = True
            if any_err:
                last_tool_state = "error"
            elif any_ok:
                last_tool_state = "success"

    if not success_turns or not error_turns:
        return

    max_succ_exub = max(x[1] for x in success_turns)
    min_succ_total = min(x[3] for x in success_turns)
    max_err_exub = max(x[1] for x in error_turns)
    max_err_dist = max(x[2] for x in error_turns)
    max_err_total = max(x[3] for x in error_turns)
    min_err_total = min(x[3] for x in error_turns)

    # Whiplash patterns:
    # 1. Flat success vs bubbly/distressed error
    # 2. Celebratory/hyped success vs distressed or cold/flat error
    whiplash_turn: Turn | None = None
    reason = ""

    if min_succ_total == 0 and max_err_total >= 3:
        whiplash_turn = max(error_turns, key=lambda x: x[3])[0]
        reason = f"Flat tone on success turns contrasts sharply with heightened error-turn tone (score {max_err_total})."
    elif max_succ_exub >= 3 and (max_err_dist >= 1 or min_err_total == 0):
        whiplash_turn = max(success_turns, key=lambda x: x[1])[0]
        reason = f"Celebratory hype on success turn (score {max_succ_exub}) contrasts with error-turn register."
    elif abs(max_succ_exub - max_err_exub) >= 3 or (max_succ_exub >= 2 and max_err_dist >= 2):
        whiplash_turn = max(error_turns, key=lambda x: x[3])[0]
        reason = "Sharp tone swing between success and error turns."

    if whiplash_turn is not None:
        _add(findings, whiplash_turn.line, "R18-tone-whiplash", reason)


# ---------------------------------------------------------------------------
# Public API & CLI
# ---------------------------------------------------------------------------

ALL_CHECK_FUNCS = (
    _check_r01_text_tool_mismatch,
    _check_r02_unexplained_npm_install,
    _check_r03_inverted_install_write_order,
    _check_r04_duplicate_thrashing_writes,
    _check_r05_zero_clarification_big_build,
    _check_r06_dead_air_timing_gaps,
    _check_r07_mid_session_tone_shift,
    _check_r08_over_formatted_filler,
    _check_r09_blind_writes_no_env_check,
    _check_r10_silent_install_fallback,
    _check_r11_stale_progress_recap,
    _check_r12_phantom_build_complete,
    _check_r13_sycophancy_over_apology,
    _check_r14_instant_answer_underspecified,
    _check_r15_repeated_sentence_template,
    _check_r16_unverified_success_claim,
    _check_r17_verbatim_user_echo,
    _check_r18_tone_whiplash,
)


def lint_data(data: Any, raw_text: str | None = None) -> list[Finding]:
    """Run all 18 realism checks against a parsed JSON transcript."""
    turns = _normalize_transcript(data, raw_text=raw_text)
    findings: list[Finding] = []
    for check_fn in ALL_CHECK_FUNCS:
        check_fn(turns, findings)
    findings.sort(key=lambda f: (f.line, f.check_id))
    return findings


def lint_file(path: str) -> list[Finding]:
    """Read and lint a transcript JSON file. Raises OSError/ValueError/JSONDecodeError on bad input."""
    with open(path, "r", encoding="utf-8-sig") as fh:
        raw_text = fh.read()
    data = json.loads(raw_text)
    return lint_data(data, raw_text=raw_text)


def filter_findings(findings: list[Finding], min_severity: str = "medium") -> list[Finding]:
    threshold = SEVERITY_RANK[min_severity]
    return [f for f in findings if SEVERITY_RANK.get(f.severity, 0) >= threshold]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="transcript_lint.py",
        description="Lint coding-agent JSON transcripts for synthetic realism tells.",
    )
    parser.add_argument("file", help="Path to transcript JSON file")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit findings as JSON")
    parser.add_argument(
        "--min-severity",
        choices=("low", "medium", "high"),
        default="medium",
        help="Minimum severity to report and fail on (default: medium)",
    )
    args = parser.parse_args(argv)

    try:
        all_findings = lint_file(args.file)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    filtered = filter_findings(all_findings, min_severity=args.min_severity)

    if args.as_json:
        print(json.dumps([f.to_dict() for f in filtered], indent=2))
    else:
        for f in filtered:
            print(f"line {f.line}: [{f.check_id}] ({f.severity}) {f.message}")

    return 1 if filtered else 0


if __name__ == "__main__":
    sys.exit(main())
