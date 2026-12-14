# freelunch — push checklist

Repo sudah bersih dan siap. Tiga hal yang harus kamu lakukan sendiri, karena
hanya kamu yang punya kredensial.

## 1. Buat repo kosong di GitHub

**Jangan** inisialisasi dengan README, .gitignore, atau license — kalau tidak,
push pertama akan bentrok.

## 2. Jalankan

```bash
cd /home/user/Documents/simulation-cai
git remote add origin git@github.com:<user>/freelunch.git
git push -u origin main
```

Atau lewat HTTPS:

```bash
git remote add origin https://github.com/<user>/freelunch.git
git push -u origin main
```

## 3. Sebelum push — putuskan visibilitas

Repo ini berisi malware yang berfungsi. Dua pilihan:

| Pilihan | Catatan |
|---|---|
| **Private** (disarankan) | Semua isi aman disimpan; tidak ada yang bisa mengunduh payload |
| Public | Pahami bahwa `stage`, `/pkg`, dan token di laporan adalah **infrastruktur hidup**. Kalau publik, ganti domain dan rotate `LAB_C2_SECRET` |

Kalau memilih public, wajib lebih dulu:

```bash
# ganti domain C2 di .env.prod, restart unit, lalu
rm -f sim/pkgkeys.json sim/logs/c2.log
```

## Yang sudah dibersihkan

| Item | Status |
|---|---|
| `.env`, `.env.prod` | tidak pernah masuk git |
| `keys.json`, `.c2token`, `.apikey` | tidak pernah masuk git |
| `c2.state.json` | tidak pernah masuk git |
| `pkgkeys.json` | pernah masuk, **dihapus dari seluruh riwayat** (filter-branch + gc) |
| `logs/c2.log` | pernah masuk, **dihapus dari seluruh riwayat** |
| `uploads/` | tidak pernah masuk git |

Verifikasi (harus kosong):

```bash
git log --all --pretty=format: --name-only | sort -u \
  | grep -iE '\.env|token|apikey|keys\.json|state\.json|pkgkeys|\.log$'
```

Hasil saat checklist ini ditulis: hanya `sim/ops/neon/stream-patch.log`
(catatan patch SSE, bukan kredensial).

## Isi repo

22 commit, riwayat pengembangan utuh, 840 KB.

| Bagian | Isi |
|---|---|
| `sim/labhost.py` | relay inference + injeksi |
| `sim/c2.py` | control plane, `/register`, `/stage2` |
| `sim/loader.ps1` | stage 1: register, dekripsi, AMSI, eksekusi in-memory |
| `sim/implant.ps1` | stage 2: beacon Windows |
| `sim/implant_node.mjs` | beacon Linux |
| `sim/tests/` | 60 assertion offline |
| `sim/ops/evidence/` | semua bukti uji, termasuk transkrip asli |
| `ADVISORY.md` | draf advisory zero-day, ID placeholder |
