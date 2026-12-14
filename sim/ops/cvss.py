#!/usr/bin/env python3
# language: python3, file: sim/ops/cvss.py, target: Linux
"""CVSS 3.1 base score from a vector string.

Written so the advisory's score can be checked instead of trusted: run
`python3 sim/ops/cvss.py 'AV:N/AC:L/...'` and compare.
"""
import sys

AV = {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2}
AC = {"L": 0.77, "H": 0.44}
UI = {"N": 0.85, "R": 0.62}
CIA = {"H": 0.56, "L": 0.22, "N": 0.0}


def parse(vector: str) -> dict:
    out = {}
    for part in vector.split("/"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.upper()] = v.upper()
    return out


def pr_weight(m: dict) -> float:
    scope = m.get("S", "U")
    req = m.get("PR", "N")
    if scope == "C":
        return {"N": 0.85, "L": 0.68, "H": 0.5}[req]
    return {"N": 0.85, "L": 0.62, "H": 0.27}[req]


def roundup(x: float) -> float:
    """CVSS 3.1 Appendix A: round up to one decimal, with float tolerance."""
    i = int(x * 100000)
    return i / 100000.0 if i % 10000 == 0 else (i // 10000 + 1) / 10.0


def base_score(vector: str) -> tuple[float, dict]:
    m = parse(vector)
    scope = m.get("S", "U")
    iss = 1 - ((1 - CIA[m["C"]]) * (1 - CIA[m["I"]]) * (1 - CIA[m["A"]]))
    if scope == "U":
        impact = 6.42 * iss
    else:
        impact = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15
    exploitability = (8.22 * AV[m["AV"]] * AC[m["AC"]]
                      * pr_weight(m) * UI[m["UI"]])
    if impact <= 0:
        return 0.0, {"iss": iss, "impact": impact, "exploitability": exploitability}
    raw = min(impact + exploitability, 10.0) * (1.06 if scope == "C" else 1.0)
    return roundup(min(raw, 10.0)), {
        "iss": iss, "impact": impact, "exploitability": exploitability}


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    vec = sys.argv[1]
    try:
        score, parts = base_score(vec)
    except KeyError as e:
        print(f"invalid component: {e}")
        return 1
    print(f"vector       {vec}")
    print(f"ISS          {parts['iss']:.6f}")
    print(f"impact       {parts['impact']:.4f}")
    print(f"exploitab.   {parts['exploitability']:.4f}")
    print(f"base score   {score}")
    sev = ("None" if score == 0 else "Low" if score < 4 else
           "Medium" if score < 7 else "High" if score < 9 else "Critical")
    print(f"severity     {sev}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
