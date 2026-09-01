from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from netwatch_command.checks import CheckResult
from netwatch_command.store import connect, latest_results, save_result


class StoreTests(unittest.TestCase):
    def test_latest_results_replaces_stale_address_for_same_target(self):
        with TemporaryDirectory() as tmp:
            con = connect(Path(tmp) / "netwatch.db")
            old = CheckResult(
                target_type="container",
                name="crafty-container",
                address="long-uncompressed-port-list",
                status="HEALTHY",
                latency_ms=None,
                detail="old",
                checked_at="2026-08-22T00:00:00+00:00",
            )
            current = CheckResult(
                target_type="container",
                name="crafty-container",
                address="*:25500-25600/tcp",
                status="HEALTHY",
                latency_ms=None,
                detail="current",
                checked_at="2026-08-23T00:00:00+00:00",
            )
            save_result(con, old)
            save_result(con, current)

            rows = latest_results(con)

            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["address"], "*:25500-25600/tcp")
            self.assertEqual(rows[0]["detail"], "current")

    def test_latest_results_retains_address_identity_for_non_containers(self):
        with TemporaryDirectory() as tmp:
            con = connect(Path(tmp) / "netwatch.db")
            for target_type in ("device", "service"):
                for address in ("192.0.2.10", "192.0.2.11"):
                    save_result(con, CheckResult(
                        target_type=target_type,
                        name="duplicate-name",
                        address=address,
                        status="ONLINE",
                        latency_ms=1.0,
                        detail="current",
                        checked_at="2026-08-23T00:00:00+00:00",
                    ))

            rows = latest_results(con)

            addresses_by_type = {
                target_type: {
                    row["address"]
                    for row in rows
                    if row["target_type"] == target_type
                }
                for target_type in ("device", "service")
            }
            self.assertEqual(
                addresses_by_type,
                {
                    "device": {"192.0.2.10", "192.0.2.11"},
                    "service": {"192.0.2.10", "192.0.2.11"},
                },
            )

    def test_latest_results_suppresses_persisted_hermes_sandbox(self):
        with TemporaryDirectory() as tmp:
            con = connect(Path(tmp) / "netwatch.db")
            save_result(con, CheckResult(
                target_type="container",
                name="hermes-2a873254",
                address="no-published-ports",
                status="HEALTHY",
                latency_ms=None,
                detail="runtime=running",
                checked_at="2026-08-23T00:00:00+00:00",
            ))

            self.assertEqual(latest_results(con), [])


if __name__ == "__main__":
    unittest.main()
