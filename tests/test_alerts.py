from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import threading
import time
import unittest
from unittest.mock import patch

from netwatch_command.checks import CheckResult
from netwatch_command.monitor import format_alert, main, run_once
from netwatch_command.store import AlertEvent, connect, recent_alerts, save_result


def result(
    status: str,
    *,
    target_type: str = "device",
    name: str = "router",
    address: str = "192.0.2.1",
    checked_at: str = "2026-09-01T12:00:00+00:00",
    detail: str = "check detail",
) -> CheckResult:
    return CheckResult(
        target_type=target_type,
        name=name,
        address=address,
        status=status,
        latency_ms=None,
        detail=detail,
        checked_at=checked_at,
    )


class AlertStoreTests(unittest.TestCase):
    def test_first_observation_and_unchanged_status_are_silent(self):
        with TemporaryDirectory() as tmp:
            con = connect(Path(tmp) / "netwatch.db")

            self.assertIsNone(save_result(con, result("ONLINE")))
            self.assertIsNone(save_result(con, result("ONLINE")))
            self.assertEqual(recent_alerts(con), [])

    def test_one_incident_duplicate_suppression_and_one_recovery(self):
        with TemporaryDirectory() as tmp:
            con = connect(Path(tmp) / "netwatch.db")
            save_result(con, result("ONLINE"))

            incident = save_result(
                con,
                result(
                    "OFFLINE",
                    checked_at="2026-09-01T12:01:00+00:00",
                    detail="no ping response",
                ),
            )
            duplicate = save_result(
                con,
                result("OFFLINE", checked_at="2026-09-01T12:02:00+00:00"),
            )
            recovery = save_result(
                con,
                result(
                    "ONLINE",
                    checked_at="2026-09-01T12:03:00+00:00",
                    detail="ping response received",
                ),
            )

            self.assertEqual(incident.kind, "incident")
            self.assertEqual((incident.previous_status, incident.new_status), ("ONLINE", "OFFLINE"))
            self.assertIsNone(duplicate)
            self.assertEqual(recovery.kind, "recovery")
            self.assertEqual((recovery.previous_status, recovery.new_status), ("OFFLINE", "ONLINE"))

            stored = recent_alerts(con)
            self.assertEqual([alert["kind"] for alert in stored], ["recovery", "incident"])
            self.assertEqual(stored[0]["detail"], "ping response received")
            self.assertEqual(stored[0]["occurred_at"], "2026-09-01T12:03:00+00:00")
            self.assertEqual(stored[0]["target_type"], "device")
            self.assertEqual(stored[0]["name"], "router")
            self.assertEqual(stored[0]["address"], "192.0.2.1")
            self.assertEqual(len(recent_alerts(con, limit=1)), 1)

    def test_container_identity_survives_mutable_address(self):
        with TemporaryDirectory() as tmp:
            con = connect(Path(tmp) / "netwatch.db")
            save_result(
                con,
                result(
                    "HEALTHY",
                    target_type="container",
                    name="jellyfin",
                    address="0.0.0.0:8097->8096/tcp",
                ),
            )

            alert = save_result(
                con,
                result(
                    "STOPPED",
                    target_type="container",
                    name="jellyfin",
                    address="no-published-ports",
                    checked_at="2026-09-01T12:01:00+00:00",
                ),
            )

            self.assertIsNotNone(alert)
            self.assertEqual(alert.previous_status, "HEALTHY")
            self.assertEqual(alert.address, "no-published-ports")

    def test_non_container_address_remains_part_of_identity(self):
        with TemporaryDirectory() as tmp:
            con = connect(Path(tmp) / "netwatch.db")
            save_result(con, result("ONLINE", address="192.0.2.1"))

            self.assertIsNone(save_result(con, result("OFFLINE", address="192.0.2.2")))

    def test_concurrent_identical_transitions_create_exactly_one_alert(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "netwatch.db"
            baseline = connect(db_path)
            save_result(baseline, result("ONLINE"))
            baseline.close()
            ready = threading.Barrier(3)
            first_insert_started = threading.Event()
            alerts = []
            errors = []

            def worker(first: bool) -> None:
                con = connect(db_path)
                try:
                    if first:

                        def pause_insert() -> None:
                            first_insert_started.set()
                            time.sleep(0.25)

                        con.create_function("pause_insert", 0, pause_insert)
                        con.execute(
                            """
                            CREATE TEMP TRIGGER pause_check_insert
                            BEFORE INSERT ON check_results
                            BEGIN
                                SELECT pause_insert();
                            END
                            """
                        )
                    ready.wait()
                    if not first:
                        self.assertTrue(first_insert_started.wait(timeout=2))
                    alerts.append(
                        save_result(
                            con,
                            result("OFFLINE", checked_at="2026-09-01T12:01:00+00:00"),
                        )
                    )
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    con.close()

            threads = [
                threading.Thread(target=worker, args=(True,)),
                threading.Thread(target=worker, args=(False,)),
            ]
            for thread in threads:
                thread.start()
            ready.wait()
            for thread in threads:
                thread.join(timeout=3)

            self.assertFalse(any(thread.is_alive() for thread in threads))
            self.assertEqual(errors, [])
            self.assertEqual(sum(alert is not None for alert in alerts), 1)
            con = connect(db_path)
            self.assertEqual(len(recent_alerts(con)), 1)

    def test_invalid_target_status_combinations_do_not_write(self):
        invalid_results = (
            result("HEALTHY", target_type="device"),
            result("HEALTHY", target_type="service"),
            result("ONLINE", target_type="container"),
            result("UNHEALTHY", target_type="device"),
            result("ONLINE", target_type="unknown"),
        )
        with TemporaryDirectory() as tmp:
            con = connect(Path(tmp) / "netwatch.db")
            save_result(con, result("ONLINE"))

            for invalid in invalid_results:
                with self.subTest(target_type=invalid.target_type, status=invalid.status):
                    with self.assertRaises(ValueError):
                        save_result(con, invalid)

            count = con.execute("SELECT COUNT(*) FROM check_results").fetchone()[0]
            self.assertEqual(count, 1)
            self.assertEqual(recent_alerts(con), [])

    def test_failed_alert_insert_rolls_back_check_result(self):
        with TemporaryDirectory() as tmp:
            con = connect(Path(tmp) / "netwatch.db")
            save_result(con, result("ONLINE"))
            con.execute(
                """
                CREATE TEMP TRIGGER reject_alert
                BEFORE INSERT ON alert_events
                BEGIN
                    SELECT RAISE(ABORT, 'reject alert');
                END
                """
            )

            with self.assertRaises(sqlite3.IntegrityError):
                save_result(con, result("OFFLINE"))

            count = con.execute("SELECT COUNT(*) FROM check_results").fetchone()[0]
            self.assertEqual(count, 1)
            self.assertEqual(recent_alerts(con), [])
            con.execute("DROP TRIGGER reject_alert")
            self.assertIsNotNone(save_result(con, result("OFFLINE")))


class AlertMonitorTests(unittest.TestCase):
    def test_run_once_keeps_results_return_and_reports_new_alert(self):
        healthy = result("HEALTHY", target_type="container", name="jellyfin")
        failed = result(
            "UNHEALTHY",
            target_type="container",
            name="jellyfin",
            checked_at="2026-09-01T12:01:00+00:00",
        )
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "devices.toml"
            db_path = Path(tmp) / "netwatch.db"
            config_path.write_text("")
            with patch("netwatch_command.monitor.collect_docker_containers", return_value=[healthy]):
                run_once(config_path, db_path)
            alerts = []
            with patch("netwatch_command.monitor.collect_docker_containers", return_value=[failed]):
                results = run_once(config_path, db_path, on_alert=alerts.append)

        self.assertEqual(results, [failed])
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].kind, "incident")

    def test_alert_callback_failure_does_not_stop_monitoring(self):
        healthy = [
            result("HEALTHY", target_type="container", name="one"),
            result("HEALTHY", target_type="container", name="two"),
        ]
        failed = [
            result("UNHEALTHY", target_type="container", name="one"),
            result("STOPPED", target_type="container", name="two"),
        ]
        callback = unittest.mock.Mock(side_effect=RuntimeError("observer failed"))
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "devices.toml"
            db_path = Path(tmp) / "netwatch.db"
            config_path.write_text("")
            with patch("netwatch_command.monitor.collect_docker_containers", return_value=healthy):
                run_once(config_path, db_path)
            with patch("netwatch_command.monitor.collect_docker_containers", return_value=failed):
                with self.assertLogs("netwatch_command.monitor", level="ERROR") as logs:
                    results = run_once(config_path, db_path, on_alert=callback)

            stored_alerts = recent_alerts(connect(db_path))

        self.assertEqual(results, failed)
        self.assertEqual(callback.call_count, 2)
        self.assertEqual(len(logs.output), 2)
        self.assertEqual(len(stored_alerts), 2)

    def test_alerts_only_is_silent_without_changes(self):
        with patch("netwatch_command.monitor.run_once", return_value=[result("ONLINE")]), patch(
            "sys.argv", ["netwatch", "--once", "--alerts-only"]
        ):
            output = StringIO()
            with redirect_stdout(output):
                main()

        self.assertEqual(output.getvalue(), "")

    def test_alerts_only_prints_only_new_state_changes(self):
        alert = AlertEvent(
            occurred_at="2026-09-01T12:01:00+00:00",
            target_type="device",
            name="router",
            address="192.0.2.1",
            previous_status="ONLINE",
            new_status="OFFLINE",
            kind="incident",
            detail="no ping response",
        )

        def fake_run_once(config_path, db_path, on_alert=None):
            on_alert(alert)
            return [result("OFFLINE")]

        with patch("netwatch_command.monitor.run_once", side_effect=fake_run_once), patch(
            "sys.argv", ["netwatch", "--once", "--alerts-only"]
        ):
            output = StringIO()
            with redirect_stdout(output):
                main()

        self.assertEqual(output.getvalue(), format_alert(alert) + "\n")
        self.assertEqual(
            format_alert(alert),
            "2026-09-01T12:01:00+00:00 INCIDENT device/router ONLINE->OFFLINE (192.0.2.1) - no ping response",
        )

    def test_format_alert_sanitizes_hostile_terminal_values(self):
        alert = AlertEvent(
            occurred_at="\x1b]0;owned\x072026-09-01T12:01:00+00:00",
            target_type="\x1b[31mdevice\x1b[0m",
            name="router\r\nforged",
            address="\x1b]8;;https://evil.invalid\x07evil\taddress\x1b]8;;\x07",
            previous_status="ON\x00LINE",
            new_status="\x1b[2JOFFLINE",
            kind="incident",
            detail="no\nresponse\x08\x7f \x1b[31mRED\x1b[0m",
        )

        formatted = format_alert(alert)

        self.assertEqual(
            formatted,
            "2026-09-01T12:01:00+00:00 INCIDENT device/router forged "
            "ON LINE->OFFLINE (evil address) - no response RED",
        )
        self.assertTrue(all(character.isprintable() for character in formatted))
        self.assertNotIn("\x1b", formatted)


if __name__ == "__main__":
    unittest.main()
