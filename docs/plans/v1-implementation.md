# NetWatch Command V1 Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** Build a local homelab monitoring dashboard that checks devices/services and records operational evidence.

**Architecture:** Python standard-library service with TOML config, ping/TCP checks, SQLite persistence, and a local HTTP dashboard. Keep V1 dependency-light so it runs cleanly on Ubuntu Server before adding Docker, alerts, and charts.

**Tech Stack:** Python 3.11+, SQLite, TOML, stdlib `http.server`, Linux `ping`, HTML/CSS/JavaScript.

---

## Acceptance criteria

- Define targets in `config/devices.toml`.
- Run checks with `python -m netwatch_command.monitor --once`.
- Store results in SQLite under `.netwatch/netwatch.db`.
- Serve dashboard at `http://127.0.0.1:8088`.
- Tests pass with `python -m unittest discover -v`.

## Next implementation tasks

### Task 1: Add Docker awareness

**Objective:** Read Docker container status without exposing env secrets.

**Files:**
- Create: `netwatch_command/docker_status.py`
- Modify: `netwatch_command/app.py`
- Test: `tests/test_docker_status.py`

**Verification:** Run `docker ps --format` manually and expose only name/image/status/ports.

### Task 2: Add incident report generator

**Objective:** Convert failed checks into readable troubleshooting reports.

**Files:**
- Create: `netwatch_command/incidents.py`
- Test: `tests/test_incidents.py`

**Verification:** Simulate offline device + closed port and generate a Markdown report.

### Task 3: Add portfolio case study draft

**Objective:** Document the project as proof-of-work.

**Files:**
- Create: `docs/case-study.md`

**Verification:** Case study explains mission, environment, checks, validation, and next improvements without leaking private network details.
