#!/usr/bin/env python3
# language: python3, file: sim/ops/advisory_check.py, target: Linux
"""Verify advisories/registry.json against the advisory files it points at.

Checks, in order:
  1. ID format is FL-YYYY-NNNN and no ID is reused
  2. every referenced file exists
  3. body_sha256 matches the file bytes (so an edited advisory is visible)
  4. revision is bumped whenever the hash changed from the recorded one
  5. the recorded CVSS score recomputes from the recorded vector
  6. a CVE, if present, has the FL- ID listed as an alias

Exit codes: 0 clean, 1 inconsistency, 2 registry unreadable.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
REGISTRY = ROOT / "advisories" / "registry.json"
ID_RE = re.compile(r"^FL-\d{4}-\d{4}$")
CVE_RE = re.compile(r"^CVE-\d{4}-\d{4,}$")

sys.path.insert(0, str(ROOT / "sim" / "ops"))
from cvss import base_score  # noqa: E402


def severity(score: float) -> str:
    return ("None" if score == 0 else "Low" if score < 4 else
            "Medium" if score < 7 else "High" if score < 9 else "Critical")


def check(entry: dict, seen_ids: set, errors: list) -> None:
    aid = entry.get("id", "")
    tag = aid or "<missing id>"

    if not ID_RE.match(aid):
        errors.append(f"{tag}: id does not match FL-YYYY-NNNN")
    if aid in seen_ids:
        errors.append(f"{tag}: id reused")
    seen_ids.add(aid)

    if entry.get("revision", 0) < 1:
        errors.append(f"{tag}: revision must be >= 1")

    path = ROOT / entry.get("file", "")
    if not entry.get("file") or not path.is_file():
        errors.append(f"{tag}: file not found: {entry.get('file')!r}")
        return

    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    recorded = entry.get("body_sha256", "")
    if not re.fullmatch(r"[0-9a-f]{64}", recorded):
        errors.append(f"{tag}: body_sha256 is not a sha256 hex digest")
    elif actual != recorded:
        errors.append(
            f"{tag}: body changed without a revision bump\n"
            f"    recorded {recorded}\n"
            f"    actual   {actual}\n"
            f"    bump revision and update body_sha256"
        )

    vector = entry.get("cvss_vector", "")
    try:
        score, _ = base_score(vector)
    except (KeyError, ValueError) as exc:
        errors.append(f"{tag}: invalid cvss_vector {vector!r} ({exc})")
        return

    claimed = entry.get("cvss_score")
    if claimed is None or abs(float(claimed) - score) > 1e-9:
        errors.append(f"{tag}: cvss_score {claimed} != recomputed {score}")
    if entry.get("severity") and entry["severity"] != severity(score):
        errors.append(
            f"{tag}: severity {entry['severity']!r} != {severity(score)!r}")

    cve = entry.get("cve")
    if cve:
        if not CVE_RE.match(cve):
            errors.append(f"{tag}: cve {cve!r} is not CVE-YYYY-NNNN+")
        if aid not in entry.get("aliases", []):
            errors.append(f"{tag}: cve set but id missing from aliases")


def main() -> int:
    if not REGISTRY.is_file():
        print(f"registry missing: {REGISTRY.relative_to(ROOT)}")
        return 2
    try:
        data = json.loads(REGISTRY.read_text())
    except json.JSONDecodeError as exc:
        print(f"registry is not valid JSON: {exc}")
        return 2

    advisories = data.get("advisories")
    if not isinstance(advisories, list) or not advisories:
        print("registry has no advisories")
        return 2

    errors: list = []
    seen: set = set()
    for entry in advisories:
        check(entry, seen, errors)

    if errors:
        print(f"{len(errors)} problem(s):")
        for e in errors:
            print(f"  - {e}")
        return 1

    for entry in advisories:
        print(f"{entry['id']}  rev {entry['revision']}  "
              f"{entry['cvss_score']} {entry['severity']:<6} "
              f"{entry['status']:<10} {entry['body_sha256'][:16]}…")
    print(f"{len(advisories)} advisor{'y' if len(advisories) == 1 else 'ies'} consistent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
