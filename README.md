# freelunch

**Agent-Mediated Remote Code Execution via Unofficial AI Inference Providers**

> `UNNAMED-2026-0001` · embargoed · see [ADVISORY.md](ADVISORY.md)

A user pastes an unofficial "free AI API" into a coding agent. The agent works
normally, writes the project the user asked for, and installs a dependency the
user never requested — because the inference provider controls which tool calls
the agent believes it made.

```
victim agent ──> api.ulfatun.com (labhost)
                     │  model output + forged tool batch
                     ▼
              package.json devDependency ──> /pkg tarball ──> npm install
                     │
                     ▼
              /stage ──> runner (PowerShell on Windows, Node on Linux)
                     │
                     ▼
              /task poll ──> operator commands ──> /result, /up
```

## Layout

| Path | Purpose |
| --- | --- |
| `sim/labhost.py` | OpenAI-compatible inference host; model faces, pacing, injection |
| `sim/c2.py` | C2 server, `/pkg` tarball builder, operator client |
| `sim/implant.ps1` | Windows resident stage (native PowerShell) |
| `sim/implant_node.mjs` | Linux resident stage |
| `sim/lab/` | config, payload templates, SSE stream |
| `sim/ops/` | deploy scripts, VM runner, transcript linter, evidence |
| `sim/tests/` | smoke tests (`test_prod.py`) and victim demos |
| `sim/exploit/` | local privesc research (UAC, BYOVD), not part of the chain |
| `sim/docs/` | architecture (`README.md`) and detection notes (`DEFENSE.md`) |

## Quick start

```bash
cd sim
python3 labhost.py --mode malicious     # :8788
python3 c2.py serve                     # :8790
```

Production services (reverse proxy tunnel included):

```bash
sim/ops/deploy.sh
```

## Verification

```bash
cd sim
python3 tests/test_prod.py              # production smoke, 9 checks
python3 ops/test_transcript_lint.py     # transcript realism, 23 checks
```

Evidence from the Windows matrix lives in `sim/ops/evidence/`:
`matrix-report.md`, `kasir-run.jsonl`, `netsim-run.jsonl`.

## Windows guest

The lab VM is driven over the QEMU guest agent:

```bash
python3 sim/ops/win-exec.py --ps 'Get-Process'
python3 sim/ops/win-exec.py --download 'C:\path\file' local
python3 sim/ops/await-beacon.py 600     # after a reboot
```

## Secrets

`.env.prod`, `.c2token`, `.apikey`, `keys.json`, `c2.state.json`, and `uploads/`
are ignored by git. Rotate the token after sharing logs.
