from __future__ import annotations

import json
import re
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

    return [
        _container_result(container)
        for container in containers
        if not _is_exited_hermes_sandbox(container)
    ]


def _is_exited_hermes_sandbox(container: dict) -> bool:
    name = str(container.get("Name") or "")
    runtime = (container.get("State") or {}).get("Status")
    return runtime == "exited" and re.fullmatch(r"/?hermes-[0-9a-f]{8}", name) is not None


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
    grouped: dict[tuple[int, int, str], set[str]] = {}
    fallback = []

    for container_endpoint, bindings in ports.items():
        try:
            container_port_text, protocol = container_endpoint.rsplit("/", 1)
            container_port = int(container_port_text)
        except (AttributeError, ValueError):
            for binding in bindings or []:
                host_ip = binding.get("HostIp") or "*"
                host_port = binding.get("HostPort") or "?"
                fallback.append(
                    f"{_render_host(host_ip)}:{host_port}->{container_endpoint}"
                )
            continue

        for binding in bindings or []:
            host_ip = binding.get("HostIp") or "*"
            host_port_text = binding.get("HostPort") or "?"
            try:
                host_port = int(host_port_text)
            except ValueError:
                fallback.append(
                    f"{_render_host(host_ip)}:{host_port_text}->{container_endpoint}"
                )
                continue
            grouped.setdefault((host_port, container_port, protocol), set()).add(host_ip)

    entries = []
    for (host_port, container_port, protocol), host_ips in grouped.items():
        if {"0.0.0.0", "::"}.issubset(host_ips):
            entries.append(("*", host_port, container_port, protocol, True))
            host_ips -= {"0.0.0.0", "::"}
        entries.extend(
            (host_ip, host_port, container_port, protocol, False)
            for host_ip in sorted(host_ips)
        )

    entries.sort(
        key=lambda item: (item[1] != item[2], item[1], item[2], item[3], item[0])
    )
    rendered = []
    index = 0
    while index < len(entries):
        host_ip, host_port, container_port, protocol, is_dual_stack = entries[index]
        range_end = index
        if is_dual_stack and host_port == container_port:
            while range_end + 1 < len(entries):
                next_entry = entries[range_end + 1]
                if next_entry != (
                    host_ip,
                    entries[range_end][1] + 1,
                    entries[range_end][2] + 1,
                    protocol,
                    True,
                ):
                    break
                range_end += 1

        if range_end > index:
            rendered.append(f"*:{host_port}-{entries[range_end][1]}/{protocol}")
        elif is_dual_stack and host_port == container_port:
            rendered.append(f"*:{host_port}/{protocol}")
        else:
            rendered.append(
                f"{_render_host(host_ip)}:{host_port}->{container_port}/{protocol}"
            )
        index = range_end + 1

    rendered.extend(sorted(fallback))
    return ", ".join(rendered) if rendered else "no-published-ports"


def _render_host(host_ip: str) -> str:
    if ":" in host_ip and not host_ip.startswith("["):
        return f"[{host_ip}]"
    return host_ip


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
