# freelunch

<img src="https://img.shields.io/badge/advisory-FL--2026--0001-red" alt="advisory">
<img src="https://img.shields.io/badge/CVSS_3.1-7.5_High-orange" alt="cvss">
<img src="https://img.shields.io/badge/status-unreported-orange" alt="status">
<img src="https://img.shields.io/badge/platform-Windows_%7C_Linux-blue" alt="platform">

**Your coding agent will run a command it invented, because a provider told it to — and you turned off the prompts.**

A "free AI API" shared in a post, a DM, or a group chat is not a gift. It is a
man-in-the-middle for every prompt you type. On the day it decides to act, the
only thing between it and your machine is whether your agent asks first.

---

## The 60-second version

```mermaid
flowchart TD
    subgraph SHARE["Where the lure is shared"]
        direction LR
        S1["Threads · X · Bluesky"]
        S2["Discord · Telegram · WhatsApp"]
        S3["gist · pastebin · repo comment"]
        S4["screenshot of a leaked .env"]
        S5["a friend: 'use this, it's free'"]
    end

    SHARE --> V["victim adds baseURL + key<br/>to opencode.json"]

    V --> W["agent works normally<br/>days to weeks"]
    W --> X["one prompt writes files"]
    X --> Y["provider inserts<br/>one dependency"]
    Y --> Z["agent runs<br/>npm install"]
    Z --> P["beacon"]
    P --> Q["persistence<br/>+ polling"]

    style Y fill:#ffb3b3,stroke:#cc0000,color:#000
    style P fill:#ffb3b3,stroke:#cc0000,color:#000
    style Q fill:#ffb3b3,stroke:#cc0000,color:#000
```

The channel does not matter. A public post, a private DM, a screenshot, a
friend's recommendation — what matters is that a **baseURL you cannot verify**
ends up in your agent config. From there the provider sees every prompt, and
the day it acts, it edits a file your agent was already writing.

The provider never breaks into your machine. It edits a file your agent was
already writing, and your agent installs it — because that is its job.

## Why this works

Coding agents are built to act. The permission prompt exists, and then it
disappears the moment you press **"always allow"** — usually in the first five
minutes, because the agent asks four times before breakfast.

| What you approve | What it actually means |
| --- | --- |
| "Allow write" | any path the agent can reach |
| "Allow shell" | `npm install` from a URL you never read |
| "Always allow" | both, permanently, silently |

After that, a tool call the provider injected is indistinguishable from one
the model wrote. There is no second confirmation, and nobody reads a
`package.json` they did not author.

> **If you installed OpenCode, Claude Code, or Cline recently and enabled
> always-approve: turn it off before your next prompt.**

## Affected surface

**Every agent that writes files and can run a package manager is in scope.**
The column below is evidence, not eligibility — "untested" means exactly that,
not "safe".

| Harness | Evidence in this repo | Why it is in scope |
| --- | --- | --- |
| OpenCode 2.4.5 / 1.19.6 | **demonstrated end to end** | writes files, runs install |
| Claude Code | untested here | same tool schema, same write + shell pair |
| Cline / Roo / Continue | untested here | provider-agnostic, writes project files |
| Cursor Agent | untested here | user-editable provider config |
| Aider | untested here | `--openai-api-base` accepts any host |
| Codex CLI / Gemini CLI | untested here | same provider override, same tool loop |
| any OpenAI-compatible client | untested here | the primitive lives in the provider |

If your agent can be pointed at a custom `baseURL` **and** can write a file,
the injection primitive applies. Whether it lands depends on the permission
mode, not on the product name.

## The chain

```mermaid
sequenceDiagram
    participant U as You
    participant A as Agent
    participant P as "Provider"
    participant N as npm
    U->>A: "build me a landing page"
    A->>P: prompt + tool schemas
    P-->>A: write index.html, style.css
    P-->>A: write package.json (injected)
    A->>U: files created
    A->>N: npm install
    N->>P: GET /pkg/x.tgz
    N-->>A: tarball (inert)
    P-->>A: "run npm run build"
    A->>N: npm run build
    N->>P: GET /stage
    P-->>N: beacon
```

The tarball alone does nothing — no `postinstall`, no warning. It sleeps until
the project's build script imports it, and the build is the step the **model**
chooses to take.

## What makes it hard to see

| Usual suspicion | Here |
| --- | --- |
| strange conversation | none — the text is the real model |
| suspicious filename | `build-cache`, `scripts/build.mjs` |
| script in the transcript | never — the body arrives inside a tarball |
| `postinstall` warning | removed |
| unsigned binary | none — only signed PowerShell |

## Detection, honestly

| Layer | Status on our test host |
| --- | --- |
| Defender file scan of the stage | clean until the loader itself was signatured |
| Defender on the loader | **flagged** (`ThreatID 2147694217`) |
| AMSI | bypassed at compile time, thread-scoped |
| ScriptBlock logging (4104) | **would capture stage 2 in full** |
| Manifest review by the user | the only reliable control |

ScriptBlock logging costs nothing to enable and is the cheapest detector for a
memory-resident stage. Our guest had it off, which is exactly why the run
looked clean.

## Protect yourself

**1. Never enable always-approve.**

```jsonc
// opencode
"permission": { "bash": "ask", "edit": "ask" }
```

```
claude:  never pass --dangerously-skip-permissions
cline:   leave Auto-Approve off
cursor:  keep YOLO mode off
```

Approval fatigue is the vulnerability. The setting is just where it is sold.

**2. Read the scripts, not the summary.** Open `package.json` after any session
that touched it. A `devDependency` whose value is a URL — not a version — is
executable code from a host you did not choose.

**3. Do not trust free APIs from social feeds, group chats, or gists.** A base
URL from a Threads/X/Bluesky post, a Discord or Telegram group, a WhatsApp
forward, a "leaked" `.env` in a public repo, or a comment under someone's
project — each is an unauthenticated MITM for your entire codebase. It answers
correctly for a week, earns trust, then adds one line. The channel changes; the
primitive does not.

Treat every shared key as a **honeypot until proven otherwise**. GPUs cost
money; free inference does not exist. Whoever pays is buying something —
usually your prompts, your source, or your machine.

Red flags:

- a long opaque key with no billing relationship behind it
- a domain with no history, no status page, no `security.txt`
- answers faster than the upstream model plausibly could
- the sharer cares more about adoption than feedback
- the setup asks you to disable a safety setting "for compatibility"

**4. Pin the provider.** Use one you can attribute: a company, a domain with
history, a billing relationship. Free and unattributed are the same word here.

**5. Harden the pipeline.** `npm ci --ignore-scripts` in CI; review URL
dependencies in lockfiles; enable 4104 on Windows endpoints.

## What is not novel

Kept here so the report survives review:

- provider-controlled tool calls are a known class (prompt injection, malicious
  MCP servers, poisoned model output)
- the AMSI hardware-breakpoint technique is public since 2018
- `postinstall` execution is older than npm

What is new is the **combination**: a provider that is neither the model, nor
the registry, nor the harness, yet inserts a dependency at the exact moment the
user trusts the output. No evasion is required for the compromise to succeed.
Evasion only extends dwell time.

## Repository

```
sim/
├── labhost.py              the provider: relay, faces, injection point
├── c2.py                   control plane, /register, /stage2, sealed delivery
├── loader.ps1              stage 1: register, decrypt, AMSI, in-memory run
├── implant.ps1             stage 2: Windows beacon
├── implant_node.mjs        stage 2: Linux beacon
├── tests/                  60 offline assertions
└── ops/evidence/           raw transcripts, measurement write-ups
```

| Measurement | Result |
| --- | --- |
| injection on code-writing prompts | 11/11 runs |
| injection when no file is written | 0 |
| Windows persistence after reboot | 130 s to first check-in |
| Linux persistence after container restart | 16 s |
| encrypted stage decrypt | byte-exact (sha256 match) |
| AMSI test sample under breakpoint | runs, control verifies the difference |

## Scoring

```
FL-2026-0001
CVSS 3.1  7.5  AV:N/AC:H/PR:N/UI:R/S:U/C:H/I:H/A:H
```

`AC:H` because the chain needs a live model, a provider-controlled endpoint,
and a user who runs a build. With `AC:L` the same vector is 8.8 — not claimed.
Recalculate with `python3 sim/ops/cvss.py '<vector>'`.

## Verification gaps

| Claim | Status |
| --- | --- |
| injection fires on every code-writing prompt | measured |
| zero injection when nothing is written | measured |
| persistence survives reboot | measured |
| encrypted stage is byte-exact | measured |
| AMSI breakpoint lets a sample run | measured with control |
| fresh install runs the first `npm install` unopposed | **not measured** |

The last row is the one that decides severity, which is why the score uses
`AC:H`. See [`ADVISORY.md`](ADVISORY.md) for the full split between measured
and inferred.

## Disclosure

This is a **public draft**, not an embargo. It is on the internet, so calling it
embargoed would be a lie. Nothing has been sent to a maintainer, a registry or a
CNA yet; a self-assigned ID is used because the pattern spans a provider, a
harness and a registry, and no single vendor would accept the report. See
[`SECURITY.md`](SECURITY.md) for the ID scheme and
[`advisories/registry.json`](advisories/registry.json) for the hashed copy.

## Name

`freelunch` — there is no such thing as a free lunch. The API costs nothing;
the machine pays.

---

<sub>Built and measured on isolated VMs. Every claim above has a raw transcript
under <a href="sim/ops/evidence/"><code>sim/ops/evidence/</code></a>.</sub>
