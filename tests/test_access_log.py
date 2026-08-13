from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from netwatch_command.app import AccessLogger


class AccessLoggerTests(unittest.TestCase):
    def test_writes_one_sanitized_request_record(self):
        with TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "access.log"
            logger = AccessLogger(log_path)

            logger.log_request(
                client_ip="127.0.0.1",
                method="GET",
                path="/status\nforged-entry",
                status=200,
                size=42,
            )
            logger.close()

            lines = log_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertIn("client=127.0.0.1", lines[0])
            self.assertIn("method=GET", lines[0])
            self.assertIn("path=/status\\nforged-entry", lines[0])
            self.assertIn("status=200", lines[0])
            self.assertIn("size=42", lines[0])

    def test_rotates_access_log_at_size_limit(self):
        with TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "access.log"
            logger = AccessLogger(log_path, max_bytes=160, backup_count=2)

            for number in range(20):
                logger.log_request("127.0.0.1", "GET", f"/request/{number}", 200, 12)
            logger.close()

            self.assertTrue(log_path.exists())
            self.assertTrue(Path(f"{log_path}.1").exists())
            self.assertFalse(Path(f"{log_path}.3").exists())

    def test_unavailable_log_path_does_not_raise(self):
        with TemporaryDirectory() as tmp:
            blocked_parent = Path(tmp) / "not-a-directory"
            blocked_parent.write_text("occupied", encoding="utf-8")

            logger = AccessLogger(blocked_parent / "access.log")
            logger.log_request("127.0.0.1", "GET", "/", 200, 10)
            logger.close()


if __name__ == "__main__":
    unittest.main()
