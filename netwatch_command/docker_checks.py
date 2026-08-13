from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

from .checks import CheckResult, utc_now_iso

DOCKER_COMMAND = ["docker", "container"]
INSPECT_FORMAT = (
    '{"Name":{{json .Name}},"State":{{json .State}},'
    '"RestartCount":{{json .RestartCount}},'
    '"NetworkSettings":{"Ports":{{json .NetworkSettings.Ports}}}}'
)


def collect_docker_containers(
    run: Callable = subprocess.run,
    timeout_seconds: float = 5.0,
) -> list[CheckResult]:
    try:
        listed = run(
            [*DOCKER_COMMAND, "ls", "-aq"],
            text=True,
            capture_output=True,
            check=True,
            timeout=timeout_seconds,
        )
        container_ids = listed.stdout.split()
        if not container_ids:
            return []

        inspected = run(
            [*DOCKER_COMMAND, "inspect", "--format", INSPECT_FORMAT, *container_ids],
            text=True,
            capture_output=True,
            check=True,
            timeout=timeout_seconds,
        )
        containers = [
            json.loads(line) for line in inspected.stdout.splitlines() if line.strip()
        ]
    except FileNotFoundError:
        return [_docker_unknown("Docker executable unavailable")]
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError):
        return [_docker_unknown("Docker inspection failed")]

    return [_container_result(container) for container in containers]


def _container_result(container: dict) -> CheckResult:
    state = container.get("State") or {}
    runtime = state.get("Status", "unknown")
    health_data = state.get("Health")
    health = health_data.get("Status", "unknown") if health_data else "not-configured"
    restarts = container.get("RestartCount", 0)
    started_at = state.get("StartedAt") or "unknown"

    return CheckResult(
        target_type="container",
        name=str(container.get("Name") or "unknown").lstrip("/"),
        address=_published_ports(container),
        status=_classify(runtime, health),
        latency_ms=None,
        detail=(
            f"runtime={runtime}; health={health}; restarts={restarts}; "
            f"started={started_at}"
        ),
        checked_at=utc_now_iso(),
    )


def _classify(runtime: str, health: str) -> str:
    if runtime == "restarting":
        return "RESTARTING"
    if runtime in {"created", "dead", "exited", "removing"}:
        return "STOPPED"
    if runtime == "paused":
        return "DEGRADED"
    if runtime != "running":
        return "UNKNOWN"
    if health == "unhealthy":
        return "UNHEALTHY"
    if health == "starting":
        return "STARTING"
    if health in {"healthy", "not-configured"}:
        return "HEALTHY"
    return "UNKNOWN"


def _published_ports(container: dict) -> str:
    ports = (container.get("NetworkSettings") or {}).get("Ports") or {}
    published = []
    for container_port, bindings in sorted(ports.items()):
        for binding in bindings or []:
            host_ip = binding.get("HostIp") or "*"
            host_port = binding.get("HostPort") or "?"
            published.append(f"{host_ip}:{host_port}->{container_port}")
    return ", ".join(published) if published else "no-published-ports"


def _docker_unknown(detail: str) -> CheckResult:
    return CheckResult(
        target_type="container",
        name="Docker Engine",
        address="local-daemon",
        status="UNKNOWN",
        latency_ms=None,
        detail=detail,
        checked_at=utc_now_iso(),
    )
