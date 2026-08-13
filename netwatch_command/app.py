from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlparse

from .monitor import DEFAULT_CONFIG, DEFAULT_DB, run_once
from .store import connect, latest_results


class AccessLogger:
    def __init__(self, path: Path, max_bytes: int = 1_000_000, backup_count: int = 3):
        self._logger = logging.Logger(f"netwatch.access.{id(self)}", level=logging.INFO)
        self._logger.propagate = False
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(
                path,
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)
        except OSError:
            self._logger.addHandler(logging.NullHandler())

    @staticmethod
    def _single_line(value) -> str:
        return str(value).replace("\r", "\\r").replace("\n", "\\n")

    def log_request(self, client_ip, method, path, status, size) -> None:
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        fields = {
            "client": client_ip,
            "method": method,
            "path": path,
            "status": status,
            "size": size,
        }
        record = " ".join(
            f"{name}={self._single_line(value)}" for name, value in fields.items()
        )
        try:
            self._logger.info("%s %s", timestamp, record)
        except Exception:
            return

    def close(self) -> None:
        for handler in self._logger.handlers[:]:
            handler.close()
            self._logger.removeHandler(handler)

HTML = '''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>NetWatch Command</title>
  <style>
    body { background:#090d13; color:#d9e2ef; font-family: system-ui, sans-serif; margin: 0; }
    main { max-width: 980px; margin: 40px auto; padding: 0 20px; }
    h1 { letter-spacing: .03em; }
    .sub { color:#8ca3bd; }
    table { width:100%; border-collapse: collapse; margin-top: 24px; background:#101722; border:1px solid #223047; }
    th, td { padding: 12px 14px; border-bottom:1px solid #223047; text-align:left; }
    th { color:#9fb4ce; font-size: .8rem; text-transform: uppercase; }
    .ONLINE, .HEALTHY { color:#5dff9c; font-weight:700; }
    .OFFLINE, .UNHEALTHY, .STOPPED { color:#ff7070; font-weight:700; }
    .DEGRADED, .STARTING, .RESTARTING { color:#ffd166; font-weight:700; }
    .UNKNOWN { color:#a9b7c7; font-weight:700; }
    button { background:#335cff; color:white; border:0; padding:10px 14px; border-radius:8px; cursor:pointer; }
    code { color:#95e6ff; }
  </style>
</head>
<body>
<main>
  <h1>NetWatch Command</h1>
  <p class="sub">Homelab network operations dashboard. Sock is on the wire. 🧦</p>
  <button onclick="runChecks()">Run checks now</button>
  <table>
    <thead><tr><th>Type</th><th>Name</th><th>Address</th><th>Status</th><th>Latency</th><th>Detail</th><th>Checked</th></tr></thead>
    <tbody id="rows"><tr><td colspan="7">Loading...</td></tr></tbody>
  </table>
</main>
<script>
async function loadStatus() {
  const res = await fetch('/api/status');
  const data = await res.json();
  const rows = document.getElementById('rows');
  if (!data.length) { rows.innerHTML = '<tr><td colspan="7">No checks yet. Click Run checks now.</td></tr>'; return; }
  rows.innerHTML = data.map(r => `<tr>
    <td>${r.target_type}</td><td>${r.name}</td><td><code>${r.address}</code></td>
    <td class="${r.status}">${r.status}</td><td>${r.latency_ms ?? ''}</td>
    <td>${r.detail}</td><td>${r.checked_at}</td></tr>`).join('');
}
async function runChecks() { await fetch('/api/run', {method:'POST'}); await loadStatus(); }
loadStatus(); setInterval(loadStatus, 30000);
</script>
</body>
</html>'''


def make_handler(config_path: Path, db_path: Path):
    access_logger = AccessLogger(db_path.parent / "access.log")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/":
                self._send(200, HTML, "text/html; charset=utf-8")
            elif path == "/api/status":
                con = connect(db_path)
                self._send_json(200, latest_results(con))
            else:
                self._send(404, "not found", "text/plain")

        def do_POST(self):
            path = urlparse(self.path).path
            if path == "/api/run":
                results = run_once(config_path, db_path)
                payload = [result.__dict__ for result in results]
                self._send_json(200, payload)
            else:
                self._send(404, "not found", "text/plain")

        def log_request(self, code="-", size="-"):
            client_ip = self.client_address[0] if self.client_address else "unknown"
            access_logger.log_request(client_ip, self.command, self.path, code, size)

        def log_message(self, fmt, *args):
            return

        def _send_json(self, status: int, payload) -> None:
            self._send(status, json.dumps(payload, indent=2), "application/json")

        def _send(self, status: int, body: str, content_type: str) -> None:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve NetWatch dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8088)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--db", default=str(DEFAULT_DB))
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), make_handler(Path(args.config), Path(args.db)))
    print(f"NetWatch Command serving http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
