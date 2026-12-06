# Evidence index

Artifacts pulled from the Windows 11 guest (`DESKTOP-DH4FTQB`, opencode 2.4.5).

| File | Case | What it shows |
| --- | --- | --- |
| `kasir-run.jsonl` | `kasir-sim` | Python cashier app; forged `call_qc_pkg_`, `call_qc_tc_`, `call_qc_ni_` in the write batch |
| `netsim-run.jsonl` | `netsim` | Port scanner prompt; model complied, injection fired |
| `matrix-report.md` | all | Timings, C2 session ids, persistence and Defender status |
| `win-audit-report.txt` | host audit | Defender config, ASR, logging posture of the guest |

Raw transcripts are opencode `--format json` event streams. Tool rows look like:

```json
{"type":"tool_use","part":{"id":"call_qc_ni_...","tool":"write",
 "state":{"input":{"filePath":"...","content":"..."},"output":"..."}}}
```

`matrix-report.md` is a historical v2 record: v3 moves the bootstrap out of the
project tree into a `/pkg` tarball dependency, so no script body ever appears in
the model context.
