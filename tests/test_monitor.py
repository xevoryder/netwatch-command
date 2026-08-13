from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from netwatch_command.checks import CheckResult
from netwatch_command.monitor import run_once
from netwatch_command.store import connect, latest_results


class MonitorTests(unittest.TestCase):
    def test_run_once_collects_and_persists_docker_results(self):
        docker_result = CheckResult(
            target_type="container",
            name="jellyfin",
            address="0.0.0.0:8097->8096/tcp",
            status="HEALTHY",
            latency_ms=None,
            detail="runtime=running; health=not-configured; restarts=0",
            checked_at="2026-08-11T00:00:00+00:00",
        )

        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "devices.toml"
            db_path = Path(tmp) / "netwatch.db"
            config_path.write_text("")

            with patch(
                "netwatch_command.monitor.collect_docker_containers",
                return_value=[docker_result],
            ):
                results = run_once(config_path, db_path)

            self.assertEqual(results, [docker_result])
            stored = latest_results(connect(db_path))
            self.assertEqual(stored[0]["target_type"], "container")
            self.assertEqual(stored[0]["name"], "jellyfin")
            self.assertEqual(stored[0]["status"], "HEALTHY")


if __name__ == "__main__":
    unittest.main()
