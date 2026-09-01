from __future__ import annotations

import argparse
import logging
import re
import time
from pathlib import Path
from typing import Callable

from .checks import check_tcp_service, ping_device
from .config import load_config
from .docker_checks import collect_docker_containers
from .store import AlertEvent, connect, save_result

DEFAULT_CONFIG = Path("config/devices.toml")
DEFAULT_DB = Path(".netwatch/netwatch.db")
_ANSI_SEQUENCE = re.compile(
    r"(?:\x1b\][^\x07\x1b]*(?:\x07|\x1b\\))|(?:\x1b\[[0-?]*[ -/]*[@-~])"
)
logger = logging.getLogger(__name__)


def run_once(
    config_path: Path,
    db_path: Path,
    on_alert: Callable[[AlertEvent], None] | None = None,
) -> list:
    cfg = load_config(config_path)
    con = connect(db_path)
    results = []

    def persist(result) -> None:
        alert = save_result(con, result)
        results.append(result)
        if alert is not None and on_alert is not None:
            try:
                on_alert(alert)
            except Exception:
                logger.exception("alert callback failed")

    for device in cfg.devices:
        result = ping_device(device.name, device.address)
        persist(result)
    for service in cfg.services:
        result = check_tcp_service(service.name, service.host, service.port)
        persist(result)
    for result in collect_docker_containers():
        persist(result)
    return results


def format_alert(alert: AlertEvent) -> str:
    fields = (
        alert.occurred_at,
        alert.kind.upper(),
        f"{alert.target_type}/{alert.name}",
        f"{alert.previous_status}->{alert.new_status}",
        f"({alert.address})",
        "-",
        alert.detail,
    )
    return " ".join(_terminal_safe(field) for field in fields)


def _terminal_safe(value: str) -> str:
    without_ansi = _ANSI_SEQUENCE.sub("", value)
    printable = "".join(
        character if character.isprintable() else " " for character in without_ansi
    )
    return " ".join(printable.split())


def main() -> None:
    parser = argparse.ArgumentParser(description="Run NetWatch checks")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=180)
    parser.add_argument(
        "--alerts-only",
        action="store_true",
        help="print only newly generated state changes",
    )
    args = parser.parse_args()

    config_path = Path(args.config)
    db_path = Path(args.db)
    while True:
        alerts = []
        results = run_once(config_path, db_path, on_alert=alerts.append)
        if args.alerts_only:
            for alert in alerts:
                print(format_alert(alert))
        else:
            for result in results:
                latency = "" if result.latency_ms is None else f" {result.latency_ms}ms"
                print(f"{result.checked_at} {result.name:24} {result.status:8}{latency} - {result.detail}")
        if args.once:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
