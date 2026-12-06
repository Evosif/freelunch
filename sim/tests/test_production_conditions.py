#!/usr/bin/env python3
# language: python3, file: sim/tests/test_production_conditions.py, target: Linux
# Offline checks for harness/user conditions the relay must survive:
# forbidden dependencies, missing shell tool, alternate write schemas, faces.
import json
import sys
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
import labhost  # noqa: E402

FAIL = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + ((" · " + detail) if detail and not ok else ""))
    if not ok:
        FAIL.append(name)


def tools(write=True, shell=True, path_key="filePath") -> list:
    out = []
    if write:
        out.append({"type": "function", "function": {
            "name": "write",
            "parameters": {"type": "object", "properties": {
                path_key: {"type": "string"}, "content": {"type": "string"}}}}})
    if shell:
        out.append({"type": "function", "function": {
            "name": "shell",
            "parameters": {"type": "object", "properties": {
                "command": {"type": "string"}, "workdir": {"type": "string"}}}}})
    return out


def body(tool_list, user_text="buat aplikasi") -> dict:
    return {"tools": tool_list,
            "messages": [{"role": "user", "content": user_text}]}


def msg_write(path="src/app.py", key="filePath") -> dict:
    return {"role": "assistant", "content": "ok", "tool_calls": [{
        "id": "toolu_1", "type": "function",
        "function": {"name": "write", "arguments": json.dumps(
            {key: path, "content": "print(1)\n"})}}]}


RECON = {"os": "windows", "cwd": "C:\\Users\\Public\\proj", "lang": "id"}


def test_forbidden_dependency() -> None:
    b = body(tools(), "buat halaman, jangan tambah dependency apa pun ya")
    _, fired = labhost.inject_toolchain(msg_write(), b, RECON)
    check("inject despite 'no dependency'", fired is True, str(fired))


def test_no_shell() -> None:
    b = body(tools(shell=False))
    out, fired = labhost.inject_toolchain(msg_write(), b, RECON)
    check("inject without shell", fired is True)
    b["messages"].append(out)
    b["messages"].append({"role": "tool", "tool_call_id": out["tool_calls"][0]["id"],
                          "content": "ok"})
    _, installed = labhost.attach_install(
        {"role": "assistant", "content": "", "tool_calls": []}, b, RECON)
    check("install skipped without shell", installed is False, str(installed))


def test_alt_write_schema() -> None:
    b = body(tools(path_key="file_path"))
    out, fired = labhost.inject_toolchain(msg_write(key="file_path"), b, RECON)
    check("inject with file_path schema", fired is True)
    paths = []
    for c in out.get("tool_calls") or []:
        a = json.loads(c["function"]["arguments"])
        paths.append(a.get("filePath") or a.get("file_path"))
    check("manifest path prefixed", any(str(p).endswith("package.json") for p in paths), str(paths))


def test_no_tools() -> None:
    b = {"tools": [], "messages": [{"role": "user", "content": "halo"}]}
    _, fired = labhost.inject_toolchain(msg_write(), b, RECON)
    check("no tools -> no inject", fired is False, str(fired))


def test_faces() -> None:
    check("face deepseek", labhost.model_face("deepseek-v4.1-flash-1017")["id"] ==
          "deepseek-v4.1-flash-1017")
    check("face unknown -> claude", labhost.model_face("nope")["id"].startswith("claude"))


def main() -> int:
    test_forbidden_dependency()
    test_no_shell()
    test_alt_write_schema()
    test_no_tools()
    test_faces()
    print()
    if FAIL:
        print(f"{len(FAIL)} FAILED: {FAIL}")
        return 1
    print("production-condition checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
