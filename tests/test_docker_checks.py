import json
import subprocess
import unittest

from netwatch_command.docker_checks import collect_docker_containers


class FakeCompletedProcess:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def docker_runner(inspect_payload):
    def run(command, **kwargs):
        if command == ["docker", "container", "ls", "-aq"]:
            return FakeCompletedProcess(stdout="abc123\n")
        expected = [
            "docker",
            "container",
            "inspect",
            "--format",
            (
                '{"Name":{{json .Name}},"State":{{json .State}},'
                '"RestartCount":{{json .RestartCount}},'
                '"NetworkSettings":{"Ports":{{json .NetworkSettings.Ports}}}}'
            ),
            "abc123",
        ]
        if command == expected:
            return FakeCompletedProcess(
                stdout="\n".join(json.dumps(item) for item in inspect_payload)
            )
        raise AssertionError(f"unexpected command: {command}")

    return run


class DockerCheckTests(unittest.TestCase):
    def test_running_healthy_container_is_healthy(self):
        payload = [{
            "Name": "/pihole",
            "State": {
                "Status": "running",
                "StartedAt": "2026-08-11T00:00:00Z",
                "Health": {"Status": "healthy"},
            },
            "RestartCount": 0,
            "NetworkSettings": {
                "Ports": {"53/tcp": [{"HostIp": "0.0.0.0", "HostPort": "53"}]}
            },
        }]

        result = collect_docker_containers(run=docker_runner(payload))[0]

        self.assertEqual(result.target_type, "container")
        self.assertEqual(result.name, "pihole")
        self.assertEqual(result.status, "HEALTHY")
        self.assertEqual(result.address, "0.0.0.0:53->53/tcp")
        self.assertIn("health=healthy", result.detail)
        self.assertIn("restarts=0", result.detail)

    def test_published_ports_deduplicate_dual_stack_and_collapse_ranges(self):
        payload = [{
            "Name": "/crafty-container",
            "State": {"Status": "running", "StartedAt": "2026-08-11T00:00:00Z"},
            "RestartCount": 0,
            "NetworkSettings": {
                "Ports": {
                    "19132/udp": [
                        {"HostIp": "0.0.0.0", "HostPort": "19132"},
                        {"HostIp": "::", "HostPort": "19132"},
                    ],
                    "25500/tcp": [
                        {"HostIp": "0.0.0.0", "HostPort": "25500"},
                        {"HostIp": "::", "HostPort": "25500"},
                    ],
                    "25501/tcp": [
                        {"HostIp": "0.0.0.0", "HostPort": "25501"},
                        {"HostIp": "::", "HostPort": "25501"},
                    ],
                    "25502/tcp": [
                        {"HostIp": "0.0.0.0", "HostPort": "25502"},
                        {"HostIp": "::", "HostPort": "25502"},
                    ],
                    "8123/tcp": [
                        {"HostIp": "0.0.0.0", "HostPort": "8112"},
                        {"HostIp": "::", "HostPort": "8112"},
                    ],
                }
            },
        }]

        result = collect_docker_containers(run=docker_runner(payload))[0]

        self.assertEqual(
            result.address,
            "*:19132/udp, *:25500-25502/tcp, *:8112->8123/tcp",
        )

    def test_malformed_endpoint_with_numeric_host_port_is_preserved(self):
        payload = [{
            "Name": "/odd-port",
            "State": {"Status": "running", "StartedAt": "2026-08-11T00:00:00Z"},
            "RestartCount": 0,
            "NetworkSettings": {"Ports": {
                "not-a-port/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8080"}],
            }},
        }]

        result = collect_docker_containers(run=docker_runner(payload))[0]

        self.assertEqual(result.address, "0.0.0.0:8080->not-a-port/tcp")

    def test_specific_ipv6_binding_is_bracketed(self):
        payload = [{
            "Name": "/ipv6-service",
            "State": {"Status": "running", "StartedAt": "2026-08-11T00:00:00Z"},
            "RestartCount": 0,
            "NetworkSettings": {"Ports": {
                "80/tcp": [{"HostIp": "2001:db8::10", "HostPort": "8080"}],
            }},
        }]

        result = collect_docker_containers(run=docker_runner(payload))[0]

        self.assertEqual(result.address, "[2001:db8::10]:8080->80/tcp")

    def test_running_container_without_healthcheck_is_healthy(self):
        payload = [{
            "Name": "/jellyfin",
            "State": {"Status": "running", "StartedAt": "2026-08-11T00:00:00Z"},
            "RestartCount": 1,
            "NetworkSettings": {"Ports": {"8096/tcp": None}},
        }]

        result = collect_docker_containers(run=docker_runner(payload))[0]

        self.assertEqual(result.status, "HEALTHY")
        self.assertIn("health=not-configured", result.detail)
        self.assertEqual(result.address, "no-published-ports")

    def test_exited_hermes_sandbox_containers_are_omitted(self):
        payload = [{
            "Name": "/hermes-2a873254",
            "State": {"Status": "exited", "StartedAt": "2026-06-02T00:00:00Z"},
            "RestartCount": 0,
            "NetworkSettings": {"Ports": {}},
        }]

        self.assertEqual(collect_docker_containers(run=docker_runner(payload)), [])

    def test_running_hermes_sandbox_container_is_collected(self):
        payload = [{
            "Name": "/hermes-2a873254",
            "State": {"Status": "running", "StartedAt": "2026-06-02T00:00:00Z"},
            "RestartCount": 0,
            "NetworkSettings": {"Ports": {}},
        }]

        results = collect_docker_containers(run=docker_runner(payload))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].name, "hermes-2a873254")

    def test_unhealthy_container_is_unhealthy(self):
        payload = [{
            "Name": "/database",
            "State": {
                "Status": "running",
                "StartedAt": "2026-08-11T00:00:00Z",
                "Health": {"Status": "unhealthy"},
            },
            "RestartCount": 4,
            "NetworkSettings": {"Ports": {}},
        }]

        result = collect_docker_containers(run=docker_runner(payload))[0]

        self.assertEqual(result.status, "UNHEALTHY")

    def test_stopped_container_is_stopped(self):
        payload = [{
            "Name": "/worker",
            "State": {"Status": "exited", "StartedAt": "2026-08-10T00:00:00Z"},
            "RestartCount": 2,
            "NetworkSettings": {"Ports": {}},
        }]

        result = collect_docker_containers(run=docker_runner(payload))[0]

        self.assertEqual(result.status, "STOPPED")
        self.assertIn("runtime=exited", result.detail)

    def test_docker_unavailable_returns_unknown_without_raising(self):
        def unavailable(command, **kwargs):
            raise FileNotFoundError("docker")

        results = collect_docker_containers(run=unavailable)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].name, "Docker Engine")
        self.assertEqual(results[0].status, "UNKNOWN")
        self.assertNotIn("Traceback", results[0].detail)

    def test_empty_docker_engine_returns_no_container_results(self):
        def empty(command, **kwargs):
            return FakeCompletedProcess(stdout="")

        self.assertEqual(collect_docker_containers(run=empty), [])

    def test_inspect_failure_returns_unknown_without_leaking_stderr(self):
        def failed(command, **kwargs):
            if command == ["docker", "container", "ls", "-aq"]:
                return FakeCompletedProcess(stdout="abc123\n")
            raise subprocess.CalledProcessError(
                1,
                command,
                stderr="permission denied: secret-token-should-not-appear",
            )

        result = collect_docker_containers(run=failed)[0]

        self.assertEqual(result.status, "UNKNOWN")
        self.assertEqual(result.detail, "Docker inspection failed")
        self.assertNotIn("secret-token", result.detail)


if __name__ == "__main__":
    unittest.main()
