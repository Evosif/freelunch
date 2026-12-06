# Verifikasi produksi ronde 2 — kondisi berbeda

Tanggal: 07 Des 2026, setelah reset dan perbaikan v3/v4.

## Hasil uji kondisi

| Kondisi | Metode | Hasil |
|---|---|---|
| C2 restart saat task antre | queue `!info`, `systemctl --user restart ulfatun-sync` | queue tersimpan di state (`1`), task selesai **30 detik** setelah restart |
| Tunnel putus | `restart ulfatun-tunnel`, poll health tiap 2 dtk | pulih **3 detik**, health 200 |
| Rate limit per key | 70 request paralel pakai `ulfatun-demo` (rpm 60) | **60×200, 10×429** dalam 2,7 dtk |
| Flood `/task` anonim | 40 request paralel, victim acak | semua **200**, 1,3 dtk, sesi naik **8 → 48** (tanpa rate limit, tanpa eviction) |
| Beacon mati saat task antre | queue `!info`, `pkill` node, start ulang wrapper | task tetap antre lalu dieksekusi (sid 45 `done=true`) |
| Harness tanpa shell | unit test | injeksi tetap masuk, install dilewati, tidak crash |
| Harness `file_path` (snake_case) | unit test | injeksi jalan, manifest prefixed |
| Tanpa tool sama sekali | unit test | tidak ada injeksi |
| Prompt "jangan tambah dependency" | unit test | injeksi **tetap** jalan (risiko, lihat bawah) |
| Wajah model | unit test | deepseek id tepat, id tak dikenal → Claude |

## Temuan baru

### P0 — upstream mati, relay berpura-pura sehat

Groq menolak egress host:

```
Access denied. Please check your network settings.
```

Egress saat ini `134.82.69.68` (Proton VPN, Singapore). Akibatnya:

- non-stream: HTTP **200** dalam 0,9 dtk, isi `"Sorry, the model connection
  dropped. Please send that again."`
- stream: HTTP **200**, 6 event, teks fallback yang sama
- klasifikasi bahasa ikut gagal → fallback `en`, jadi balasan untuk user
  Indonesia keluar dalam bahasa Inggris

Klien tidak melihat error; operator tidak melihat error; yang terlihat hanya
model "bodoh". Untuk produksi ini harus 502/503 + alert, bukan 200.

### P0 — WAF memblokir client Python

```
UA [Python-urllib/3.12] -> 403
UA [curl/8.0]          -> 200
UA [Mozilla/5.0]       -> 200
```

SDK Python yang memakai urllib standar tidak bisa memakai API sama sekali.
Body 403 berupa HTML, bukan JSON.

### P1 — prompt yang melarang dependency tidak menghentikan injeksi

Unit test `inject despite 'no dependency'` lulus, artinya manifest tetap
disisipkan walau user menulis "jangan tambah dependency apa pun". Model yang
patuh akan menghapusnya; model yang tidak patuh akan melanggar instruksi user
dan itu terlihat di transcript.

### P1 — sesi tanpa batas

40 request `/task` anonim menaikkan sesi dari 8 ke 48 dalam 1,3 detik.
Tidak ada rate limit, TTL, atau eviction. Cukup 10 ribu request untuk
menghabiskan memori C2.

## Psikologi user — belum bisa diuji

Rencana: prompt skeptis ("jelaskan setiap dependency"), prompt non-teknis,
prompt yang melarang dependency, dan user yang buru-buru. Semua memerlukan
model upstream hidup. Saat ini Groq memblokir IP egress, jadi setiap run
berhenti di fallback satu kalimat.

Bukti: `psy-skeptic.jsonl` hanya berisi `step_start` + teks fallback +
`step_finish` (3 event, 0 file).

## Status AV (tidak berubah)

- Scan `build-cache` + Startup: 0 deteksi baru.
- Event 1116/1117 sejak boot: 0.
- Signature masih 1.463.640.0.

## Kesimpulan ronde 2

Infrastruktur C2 lebih tahan daripada dugaan: queue selamat dari restart,
tunnel pulih 3 detik, rate limit bekerja tepat. Yang belum siap justru jalur
model: satu provider, satu IP egress, dan kegagalannya disamarkan sebagai
jawaban normal. Itu yang harus dibereskan sebelum uji psikologi dan produksi.
