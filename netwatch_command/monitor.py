from __future__ import annotations

import argparse
import time
from pathlib import Path

from .checks import check_tcp_service, ping_device
from .config import load_config
from .docker_checks import collect_docker_containers
from .store import connect, save_result

DEFAULT_CONFIG = Path("config/devices.toml")
DEFAULT_DB = Path(".netwatch/netwatch.db")


def run_once(config_path: Path, db_path: Path) -> list:
    cfg = load_config(config_path)
    con = connect(db_path)
    results = []
    for device in cfg.devices:
        result = ping_device(device.name, device.address)
        save_result(con, result)
        results.append(result)
    for service in cfg.services:
        result = check_tcp_service(service.name, service.host, service.port)
        save_result(con, result)
        results.append(result)
    for result in collect_docker_containers():
        save_result(con, result)
        results.append(result)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run NetWatch checks")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=180)
    args = parser.parse_args()

    config_path = Path(args.config)
    db_path = Path(args.db)
    while True:
        results = run_once(config_path, db_path)
        for result in results:
            latency = "" if result.latency_ms is None else f" {result.latency_ms}ms"
            print(f"{result.checked_at} {result.name:24} {result.status:8}{latency} - {result.detail}")
        if args.once:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
