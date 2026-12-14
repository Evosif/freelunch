# Advisory ID scheme

This repository self-assigns advisory identifiers. A self-assigned ID is not a
CVE and never pretends to be one — it exists so the write-up can be referenced,
versioned and hashed before MITRE or a CNA issues anything.

## Format

```
FL-YYYY-NNNN
```

| Field | Meaning |
|---|---|
| `FL` | Project prefix, fixed. Not a vendor code, not a CNA. |
| `YYYY` | Year of first public disclosure (or of embargo start). |
| `NNNN` | Zero-padded sequence, assigned in registration order. |

## Rules

1. **An ID is never reused.** If an advisory is withdrawn, the ID stays
   allocated and the entry is marked `withdrawn`.
2. **An ID is bound to a content hash.** `advisories/registry.json` records the
   SHA-256 of the advisory body at registration. Editing the body after
   registration means bumping `revision` and recording the new hash, so a
   holder of an old copy can tell whether the text changed.
3. **CVE supersedes, does not replace.** When a CVE is assigned,
   `cve: CVE-YYYY-NNNNN` is added and the `FL-` ID becomes an alias. Links
   using the old ID must keep resolving.
4. **No ID without a vector.** Every entry carries a CVSS 3.1 vector that can
   be re-computed with `sim/ops/cvss.py`.

## Verify

```bash
python3 sim/ops/cvss.py 'AV:N/AC:L/PR:N/UI:R/S:U/C:H/I:H/A:H'
python3 sim/ops/advisory_check.py           # hash + registry consistency
```

## Why not just wait for a CVE

A CVE describes a product defect. This work describes a **design pattern**
spread across a provider, a harness and a registry: there is no single vendor
that would accept the report, and the pattern will outlive any individual
assignment. A project ID lets the research be cited and hashed now, while the
CVE path runs in parallel.

## Contacts

| Purpose | Channel |
|---|---|
| Security reports about this repo | open a private advisory on the GitHub repo |
| Disclosure coordination | `security@` mailbox listed in `.well-known/security.txt` |

Response target: 5 working days for acknowledgement, 90 days before public
disclosure, extendable by mutual agreement.
