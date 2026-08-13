from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import platform
import re
import socket
import subprocess
import time


@dataclass(frozen=True)
class CheckResult:
    target_type: str
    name: str
    address: str
    status: str
    latency_ms: float | None
    detail: str
    checked_at: str


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ping_device(name: str, address: str, timeout_seconds: int = 2) -> CheckResult:
    flag = "-n" if platform.system().lower() == "windows" else "-c"
    timeout_flag = "-w" if platform.system().lower() != "darwin" else "-t"
    cmd = ["ping", flag, "1", timeout_flag, str(timeout_seconds), address]
    started = time.perf_counter()
    try:
        completed = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout_seconds + 1)
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        return CheckResult("device", name, address, "OFFLINE", None, str(exc), utc_now_iso())

    elapsed_ms = (time.perf_counter() - started) * 1000
    output = completed.stdout + completed.stderr
    latency = _parse_ping_latency(output) or elapsed_ms
    if completed.returncode == 0:
        return CheckResult("device", name, address, "ONLINE", round(latency, 2), "ping response received", utc_now_iso())
    return CheckResult("device", name, address, "OFFLINE", None, "no ping response", utc_now_iso())


def check_tcp_service(name: str, host: str, port: int, timeout_seconds: float = 2.0) -> CheckResult:
    started = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout_seconds):
            latency_ms = (time.perf_counter() - started) * 1000
            return CheckResult("service", name, f"{host}:{port}", "ONLINE", round(latency_ms, 2), "TCP port open", utc_now_iso())
    except OSError as exc:
        return CheckResult("service", name, f"{host}:{port}", "OFFLINE", None, f"TCP connect failed: {exc}", utc_now_iso())


def _parse_ping_latency(output: str) -> float | None:
    match = re.search(r"time[=<]([0-9.]+)\s*ms", output)
    if not match:
        return None
    return float(match.group(1))
