# Prompt Neon — lanjutan

Tiga prompt siap pakai. File prompt sudah ada di folder ini; tinggal jalankan
`agy` dari `sim/`. Satu prompt per invocation.

```bash
cd /home/user/Documents/simulation-cai/sim
```

## 1. Patch stream.py / config.py

```bash
/home/user/.local/bin/agy --dangerously-skip-permissions --disable-slash-commands \
  --add-dir /home/user/Documents/simulation-cai/sim \
  --model 'Gemini 4 Neon (High)' --print-timeout 600s \
  -p="$(cat ops/neon/ask-stream.md)"
```

Kerja: `lab/stream.py`, `lab/config.py`, `ops/neon/stream-review.md`.
Output: patch + `ops/neon/stream-patch.log` + ringkasan 10 baris.

## 2. Storefront statis

```bash
/home/user/.local/bin/agy --dangerously-skip-permissions --disable-slash-commands \
  --add-dir /home/user/Documents/simulation-cai/sim/assets \
  --model 'Gemini 4 Neon (High)' --print-timeout 600s \
  -p="$(cat ops/neon/ask-storefront.md)"
```

Output: `assets/storefront/index.html`, `styles.css`, `app.js`, `README.md`.

## 3. Checklist deployment Windows

```bash
/home/user/.local/bin/agy --dangerously-skip-permissions --disable-slash-commands \
  --add-dir /home/user/Documents/simulation-cai/sim/docs \
  --add-dir /home/user/Documents/simulation-cai/sim/ops/neon \
  --model 'Gemini 4 Neon (High)' --print-timeout 480s \
  -p="$(cat ops/neon/ask-deploy.md)"
```

Output: `docs/windows-deploy.md`.

## Catatan

- Workspace `sim/` tidak punya AGENTS.md; boundary di tiap prompt melarang
  membaca file di luar daftar, jadi AGENTS.md di parent tidak tersentuh.
- Timeout di High: ulangi dengan `--model 'Gemini 4 Neon (Medium)'`. File yang
  sudah ditulis tidak hilang.
- Prompt 1 dan 3 sama-sama menyentuh `ops/neon/`; jalankan berurutan, bukan
  bersamaan.
