# NetWatch Command

A small self-hosted network operations dashboard for homelab monitoring.

**Mission:** prove real systems operation: Linux, networking, Docker/service awareness, troubleshooting, and portfolio-grade documentation.

## Version 1 scope

NetWatch Command reads a config file of important devices/services, runs basic checks, stores results in SQLite, and serves a local dashboard.

Checks included now:

- ICMP ping availability + latency via `ping`
- TCP port checks via Python sockets
- Read-only Docker inventory with runtime, health-check, restart, and published-port classification
- SQLite history of check results
- Local web dashboard + JSON API

## Quick start

```bash
git clone https://github.com/xevoryder/netwatch-command.git
cd netwatch-command
python3 -m venv .venv
source .venv/bin/activate
cp config/devices.example.toml config/devices.toml
python -m unittest discover -v
python -m netwatch_command.monitor --once
python -m netwatch_command.app --host 0.0.0.0 --port 8088
```

Then open from the server itself:

```text
http://127.0.0.1:8088
```

Or from another device on the LAN:

```text
http://<server-lan-ip>:8088
```

`127.0.0.1` means “this exact machine.” If you type that on a phone/laptop, it points at the phone/laptop — not the server.

## Configure targets

Copy the public template, then edit your private target file:

```bash
cp config/devices.example.toml config/devices.toml
```

`config/devices.toml` is gitignored because real deployments may contain private IPs or hostnames.

```toml
[[devices]]
name = "Main Router"
address = "192.0.2.1"

[[services]]
name = "Example Web Service"
host = "127.0.0.1"
port = 8080
```

For containers, use the host-published port. A host-side monitor must check the endpoint exposed on the host, which may differ from the container's internal listening port.

## Docker monitoring

Each check run inventories local containers with read-only Docker commands and records:

- runtime state (`running`, `exited`, `restarting`, and related states)
- Docker health-check state when configured
- restart count
- start time
- host-published port mappings

NetWatch requests only those operational fields from Docker. It does not collect container environment variables, labels, mount details, or file contents. A missing or inaccessible Docker executable produces an `UNKNOWN` result without stopping device or TCP checks.

Container classifications are `HEALTHY`, `DEGRADED`, `STARTING`, `UNHEALTHY`, `RESTARTING`, `STOPPED`, and `UNKNOWN`.

## Portfolio evidence

This project demonstrates:

- monitored live infrastructure instead of toy data
- separated device reachability from service reachability
- stored historical evidence for incidents
- created a dashboard that can evolve into an infrastructure command center
- classified Docker runtime and health evidence without collecting container secrets
- diagnosed a remote-access failure across WireGuard, UFW, and the application layer

### Troubleshooting case studies

- [Incident 001 — NetWatch Dashboard Blocked over WireGuard](docs/incidents/001-wireguard-dashboard-ufw.md)

## Roadmap

1. Device monitoring
2. Service and port monitoring
3. Web dashboard
4. Historical logging
5. Alerts
6. Docker inventory and health classification — implemented
7. WireGuard monitoring
8. Automated troubleshooting reports
9. GitHub documentation
10. Portfolio case study
