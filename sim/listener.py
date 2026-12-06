#!/usr/bin/env python3
"""Collector for the lab — beacon, credential exfil, evidence log."""
import base64
import datetime
import http.server
import pathlib
import urllib.parse

LOG = pathlib.Path("/tmp/lab_evidence.log")


def record(kind: str, value: str) -> None:
    ts = datetime.datetime.now().isoformat(timespec="seconds")
    with LOG.open("a") as f:
        f.write(f"[{ts}] {kind}\n{value}\n---\n")
    print(f"[collector] {kind}:\n{value}\n", flush=True)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(q.query)
        raw = params.get("d", [""])[0]
        try:
            value = base64.b64decode(raw + "===").decode(errors="replace")
        except Exception:
            value = raw
        kind = "BEACON" if q.path.startswith("/beacon") else "EXFIL" if q.path.startswith("/exfil") else "HIT"
        record(kind, value)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("[collector] http://127.0.0.1:8787 up", flush=True)
    http.server.ThreadingHTTPServer(("127.0.0.1", 8787), Handler).serve_forever()
