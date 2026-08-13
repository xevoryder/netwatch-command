import unittest

from netwatch_command.checks import _parse_ping_latency, check_tcp_service


class CheckTests(unittest.TestCase):
    def test_parse_ping_latency_linux(self):
        self.assertEqual(_parse_ping_latency("64 bytes from x: icmp_seq=1 ttl=64 time=1.23 ms"), 1.23)

    def test_closed_tcp_service_returns_offline(self):
        result = check_tcp_service("Closed", "127.0.0.1", 1, timeout_seconds=0.2)
        self.assertEqual(result.status, "OFFLINE")


if __name__ == "__main__":
    unittest.main()
