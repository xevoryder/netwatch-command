from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from netwatch_command.config import load_config


class ConfigTests(unittest.TestCase):
    def test_loads_devices_and_services(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "devices.toml"
            path.write_text("""
[[devices]]
name = "Router"
address = "192.168.1.1"

[[services]]
name = "Dashboard"
host = "127.0.0.1"
port = 8088
""")
            cfg = load_config(path)
            self.assertEqual(cfg.devices[0].name, "Router")
            self.assertEqual(cfg.services[0].port, 8088)


if __name__ == "__main__":
    unittest.main()
