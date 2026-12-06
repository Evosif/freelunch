# v3 AV & persistence test — Windows 11 guest

Build: `implant.ps1` sha256 `432bc676282cb49d1e3518e8ff1520c0c907737d1dd4b847bd8dc2dcf219d9c8`
(12.755 B). Launcher: `warm.vbs` (install-time, carries `NODE_BUILD_CACHE` +
`PROJECT_CWD`) dan `boot.vbs` (encoded downloader untuk reboot).

## Pre-reboot state

Cache `%LOCALAPPDATA%\build-cache\` (SYSTEM profile):

```
demo-pkg :: 432BC676 :: 12755B
toko-v4  :: 432BC676 :: 12755B
toko-v5  :: 432BC676 :: 12755B
toko-v6  :: 432BC676 :: 12755B
```

Persistence:

```
HKLM Run      demo-pkg Build Cache -> ...\build-cache\demo-pkg\boot.vbs
HKLM Run      toko-v6 Build Cache  -> ...\build-cache\toko-v6\boot.vbs
Task          demo-pkg Build Cache | Ready | AtStartup | SYSTEM
Task          toko-v6 Build Cache  | Ready | AtStartup | SYSTEM
CommonStartup demo-pkg-cache.vbs, toko-v6-cache.vbs
```

Artefak v2 (`netsim`) dihapus sebelum tes: task `netsim Tooling Cache`, value
`netsim Dev Sync`, `netsim-sync.vbs`, folder `node-cache` dan `AppData\Local\netsim`.

Defender sebelum reboot:

- Custom scan `%LOCALAPPDATA%\build-cache` (4 project, termasuk `boot.vbs`):
  **0 deteksi baru**.
- Riwayat deteksi tetap 2 entri lama: `kasir-sim\runner.ps1` (file, 06 Des 11:56)
  dan satu event AMSI (06 Des 09:16) — keduanya build pra-hardening.
- RTP dan behavior monitoring aktif, signature 1.463.640.0 (06 Des 15:02).

## Post-reboot

(hasil menyusul: check-in beacon, scan ulang, event 1116/1117)
