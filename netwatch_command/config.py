from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tomllib


@dataclass(frozen=True)
class Device:
    name: str
    address: str


@dataclass(frozen=True)
class Service:
    name: str
    host: str
    port: int


@dataclass(frozen=True)
class NetWatchConfig:
    devices: list[Device]
    services: list[Service]


def load_config(path: str | Path) -> NetWatchConfig:
    config_path = Path(path)
    with config_path.open("rb") as f:
        raw = tomllib.load(f)

    devices = [Device(name=item["name"], address=item["address"]) for item in raw.get("devices", [])]
    services = [
        Service(name=item["name"], host=item["host"], port=int(item["port"]))
        for item in raw.get("services", [])
    ]
    return NetWatchConfig(devices=devices, services=services)
