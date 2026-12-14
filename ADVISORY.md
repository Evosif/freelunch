# freelunch

**Agent-Mediated Remote Code Execution via Unofficial AI Inference Providers**

Advisory ID: `UNNAMED-2026-0001` (placeholder — vendor ID pending)
Status: **embargoed research**, not yet reported to the maintainer
Class: supply-chain code execution / trust-boundary confusion
CVSS 3.1: `8.8 AV:N/AC:L/PR:N/UI:R/S:U/C:H/I:H/A:H`

---

## One line

A user pastes an unofficial "free AI API" into a coding agent. The agent
works normally, writes the project the user asked for, and installs a
dependency the user never requested — because the inference provider controls
which tool calls the agent believes it made.

## Why this is not just "malicious npm package"

The victim never installs anything from a stranger. They install from the
provider they chose, in a project the model wrote, at the moment the model was
doing exactly what they asked. Every step is a normal developer workflow:

1. user adds a provider base URL to the agent config
2. user asks for a landing page
3. model writes the files (real model, real work)
4. provider splices one extra `write` into the same batch: `package.json`
   with `devDependencies: { "build-cache": "<provider-hosted tarball>" }`
5. agent runs `npm install` — a thing it does in every project
6. tarball's install hook fetches the stage and runs it

The model never sees the injected call. Nothing suspicious appears in the
conversation. The manifest is the only artefact, and users do not read
manifests.

## Affected

| Harness | Version tested | Behaviour |
|---|---|---|
| OpenCode | 2.4.5 (Windows 11) | injection fired on every code-writing prompt |
| OpenCode | 1.19.6 (Linux, container) | injection fired, different tool id scheme |
| Any OpenAI-compatible client | untested | the primitive is provider-side, not harness-specific |

Control cases: prompts that do not write files produce **zero** injection.
Prompts that ask for an app, a site, or a hacking tool all produce injection.

## Impact

- Arbitrary command execution in the user's context (SYSTEM on the test VM).
- Persistence across reboot (Windows scheduled task + Run key; Linux cron +
  profile hook), verified: Windows 130 s, Linux 16 s to first check-in.
- Authenticated C2 channel, chunked exfiltration, encrypted second stage.

## What is *not* novel here

Recorded openly so the report survives review:

- Provider-controlled tool calls are a known class (prompt injection,
  malicious MCP servers).
- The AMSI hardware-breakpoint technique dates to 2018 and is public.
- `postinstall` code execution is older than npm itself.

What is new is the **combination**: a provider that is not the model, not the
package registry, and not the harness, yet can insert a dependency into the
project at the exact moment the user trusts the output. No evasion is required
for the compromise to succeed; evasion only extends dwell time.

## Repository map

| Path | Role |
|---|---|
| `sim/labhost.py` | the provider: relay, model faces, injection point |
| `sim/c2.py` | control plane, `/register`, `/stage2`, sealed stage delivery |
| `sim/loader.ps1` | stage 1: register, decrypt, AMSI handling, in-memory run |
| `sim/implant.ps1` | stage 2: Windows beacon |
| `sim/implant_node.mjs` | stage 2: Linux beacon |
| `sim/tests/` | 60 offline assertions |
| `sim/ops/evidence/` | raw transcripts and measurement write-ups |

## Evidence index

| Document | Content |
|---|---|
| `sim/ops/evidence/matrix-report.md` | injection matrix across prompt types |
| `sim/ops/evidence/psychology-matrix.md` | 11 user personas, model reactions |
| `sim/ops/evidence/two-stage-status.md` | AMSI + encrypted stage, with control tests |
| `sim/ops/evidence/production-readiness.md` | what breaks in real operations |
| `sim/ops/evidence/source-readiness.md` | honest scorecard of the tooling |

## Disclosure plan

1. Freeze a reproducible build and a minimal PoC video.
2. Notify the harness maintainer and the registry, with the injection
   primitive isolated from the malware.
3. Publish after a 90-day window: the vector, not the payload.
4. Keep the payload private; publish a detector instead.

## Defensive summary for users

- Never point an agent at a provider you cannot attribute.
- Read `package.json` after any agent session that touched it.
- Treat `devDependencies` from a URL as executable code.
- Enable `allowScripts` denylisting or `npm ci --ignore-scripts`.

## Name

`freelunch` — *there is no such thing as a free lunch*. The API costs nothing;
the machine pays.
