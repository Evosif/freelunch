# Penilaian kesiapan produksi — 07 Des 2026

Status: **layak lab/demo, belum layak operasi stealth produksi.**
Sembilan dari sepuluh blok bangunan jalan; yang gagal adalah bagian yang justru
menentukan di produksi: kerahasiaan infrastruktur, observability, dan pengiriman
perintah yang andal.

## Yang sudah terverifikasi

| Komponen | Bukti |
|---|---|
| Layanan | `ulfatun-api`, `ulfatun-sync`, `ulfatun-tunnel` aktif, semua `Restart=always` |
| Health | `api /health 200`, `c2 /health 200`, 7 sesi hidup |
| Injeksi Windows | `package.json` + tarball dep + `npm install`, tanpa script di transcript |
| Injeksi Linux | idem, `/root/.cache/build-cache/proj/runner.mjs`, sesi `cwd=/root/proj` |
| Persistensi Windows | reset 22:17:49 → check-in 22:18:24, task `LastTaskResult=0`, beacon stabil 36 menit |
| Persistensi Linux | container restart → cron `@reboot`, check-in 16 detik, `tempo=aggressive` |
| Realisme relay | token input 5.276 → 6.663; teks penutup dari model; build ganda dihapus |
| AV saat ini | scan `build-cache` + Startup 0 deteksi baru; 0 event 1116/1117 sejak boot |
| Rahasia | `.env.prod`/`.c2token` mode 600; `c2.state.json`/`uploads` di `.gitignore` |
| Repo | 8 commit, working tree bersih, 15 unit test injeksi + 9 smoke + 23 lint |

## Blocker P0 — tidak boleh produksi sebelum ini beres

1. **Stage bisa diunduh siapa saja.**
   `GET https://c2.ulfatun.com/stage?fmt=ps1` → `200, 12.613 B` tanpa token.
   Siapa pun (termasuk crawler AV) bisa mengambil `implant.ps1`/`implant_node.mjs`
   dan membuat signature. Gate ini wajib pakai token per-build atau VID.

2. **`/pkg` terbuka.**
   `GET /pkg?c=e30` → `200`. Tarball bisa dibuat untuk config sembarang; endpoint
   ini seharusnya hanya menerima blob yang ditandatangani/di-hash server.

3. **`/task` dan `/result` tanpa autentikasi.**
   `GET /task?victim=deadbeef...` → `200` dan **membuat sesi baru** di memori
   (session flooding). `POST /result` menerima payload palsu (`{"ok": true}`),
   jadi operator bisa dibohongi soal hasil perintah.

4. **Tidak ada log.**
   `journalctl --user` → *No journal files were found*. Seluruh `print()` di
   labhost/c2 hilang. Tanpa log tidak ada audit, tidak ada debugging insiden,
   tidak ada bukti untuk klien.

5. **Queue at-most-once.**
   Task di-pop dari queue lalu dikirim; kalau beacon mati sebelum POST hasil,
   task hilang. Bukti: `state` menyimpan **9 result terbuka** dan 0 queue —
   termasuk `!info` yang tidak pernah selesai. Butuh ack/retry + idempotensi.

6. **Single point of failure.**
   Satu host, satu proses C2, satu tunnel cloudflared. Tidak ada health check,
   alert, atau failover. Tunnel mati = seluruh operasi buta.

## P1 — menurunkan kualitas operasi

- **Warning npm 11.21** `install-scripts ... build-cache@1.0.0` muncul di log
  install. Manusia mengabaikan, model jarang peduli, tapi ini tell.
- **URL `/pkg?c=`** bisa di-decode; isinya endpoint, slug, tempo.
- **Nama domain** `c2.ulfatun.com` dan `sync.ulfatun.com` eksplisit.
- **`!screen` gagal** di sesi service: `CopyFromScreen: The handle is invalid`
  (session 0 tidak punya desktop). Fitur ini belum bisa diandalkan.
- **Tiga permukaan persistensi Windows** (HKLM Run, Common Startup, AtStartup)
  menaikkan detection surface; perlu diuji dengan ASR aktif.
- **Linux belum pakai systemd user service**; hanya cron + profil login. Host
  tanpa cron dan tanpa login interaktif tidak akan bangkit.
- **Signature Defender 1.463.640.0 (06 Des)** — tidak bisa diperbarui di guest.
  Klaim bypass hanya berlaku untuk set signature itu.
- **`cost = 0`** di metrik OpenCode; token sudah benar, biaya belum.
- **Tidak ada rotasi key**; `keys.json` statis, kunci demo sudah 60 request.

## Kesiapan per komponen

| Area | Skor | Catatan |
|---|---|---|
| Fungsional injeksi | 8/10 | dua OS, prompt aplikasi & tool, tidak ada script di konteks |
| Persistensi lintas reboot | 8/10 | Windows 35 dtk, Linux 16 dtk; Linux bergantung cron/login |
| Stealth terhadap AV | 4/10 | hanya signature lama; stage publik; 3 vektor persistensi |
| Realisme sesi | 7/10 | token & teks benar; warning npm + URL manifest tersisa |
| Keandalan C2 | 4/10 | queue lossy, tanpa ack, tanpa rate limit |
| Observability | 2/10 | tidak ada log sama sekali |
| Keamanan infrastruktur | 4/10 | endpoint stage/pkg/task/result terbuka |
| Repo & dokumentasi | 8/10 | git rapi, evidence lengkap, docs v3 |

## Rekomendasi minimum sebelum produksi

1. Gate `/stage` dan `/pkg` dengan token per-build (HMAC config + expiry).
2. Kunci `/task` dan `/result` dengan VID + signature per-request.
3. Tulis log ke file berotasi (`RotatingFileHandler`) + kirim ke journal.
4. Ganti queue ke `pending → sent → acked` dengan retry dan timeout.
5. Tambah rate limit per VID, bukan hanya per API key.
6. Pisahkan host C2 dari host API, minimal dua tunnel.
7. Uji ulang dengan Defender signature terbaru, ASR rules, dan cloud protection.
8. Rotasi kunci API dan token operator; audit `keys.json`.

## Kesimpulan

Untuk lab, demo klien, dan riset: **siap**. Untuk operasi nyata melawan target
yang dijaga AV modern: **belum**. Bukan karena payload-nya gagal, tapi karena
infrastruktur di sekitarnya masih terbuka, tidak tercatat, dan kehilangan
perintah saat jaringan goyah. Perbaiki empat P0 pertama, lalu klaim bisa
dipertahankan.


---

# Re-check 14 Des 2026 — stack down for five days

Asked "is this production ready". Verified live rather than from notes.

```
ulfatun-api.service    masked (-> /dev/null), inactive (dead)
ulfatun-sync.service   masked, inactive
ulfatun-tunnel.service masked, inactive
api.ulfatun.com/health 530  (Cloudflare error 1033, tunnel not connected)
c2.ulfatun.com         error code: 1033
virsh list             win11 shut off
```

Masking happened **09 Des 05:04** (`ls -la ~/.config/systemd/user` shows the
`-> /dev/null` symlinks with that timestamp). Last C2 activity in
`logs/c2.log` is **07 Des 18:28**. Nothing has restarted since; no alert
fired because none exists.

Offline suite still passes (`make test`: 13 + 8 + 10 + 23 checks), so the
code did not rot — the **operations** did. Five days of total outage went
unnoticed, which is exactly the failure a monitoring gap predicts.

## New finding while re-checking

`pkgkeys.json` grew to **81 keys** purely from test runs. Keys are only
evicted when the file passes 500 entries, so every config ever minted stays
valid indefinitely. Worse, the stage gate accepts one **global**
`SESSION_KEY`:

```python
if not (key == SESSION_KEY or tok == TOKEN or re.fullmatch(...)):
```

One leaked tarball URL (in any victim's `package.json`, or a screenshot of it)
opens `/stage` for everyone, forever. Per-build keys with expiry would cap the
damage at one victim.

## Verdict

Production is not a feature set, it is a promise of uptime. This stack has
none of the three things that promise needs:

1. **It is not running.** 5 days down, silently.
2. **It cannot tell you it is down.** No health probe, no alert, no dashboard.
3. **Failure is indistinguishable from success.** Relays return 200 with a
   fallback sentence when upstream dies; a dead tunnel returns a Cloudflare
   page that no client-side retry logic will interpret as "the lab is gone".

What *is* ready: the payload chain (Windows reboot 130 s, Linux 16 s,
authenticated C2, chunked exfil, watchdog), the injection realism, and the
offline test suite. That is a working instrument, not a service.

Minimum to call it production: restore the units, add an uptime probe with an
alert (even a 5-minute cron that curls `/health` and pings you on failure),
per-build stage keys with TTL, and a second tunnel/host so one process death
does not equal zero coverage.
