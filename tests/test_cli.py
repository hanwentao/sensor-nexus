from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class CLITests(unittest.TestCase):
    def test_version(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "sensor_nexus", "--version"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("sensor-nexus 0.3.0", proc.stdout)

    def test_invalid_config_exits_nonzero(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "sensor_nexus", "--log-interval", "0"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Error: invalid configuration", proc.stderr)

        proc2 = subprocess.run(
            [sys.executable, "-m", "sensor_nexus", "--address", "0x99"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertNotEqual(proc2.returncode, 0)

    def test_strict_startup_fails_and_closes_sensors(self) -> None:
        from unittest import mock

        from sensor_nexus.cli import main
        from sensor_nexus.sensors.base import SensorError

        from tests.fake_smbus import StubSensor

        bad = StubSensor("bme280", error=SensorError("no i2c"))
        argv = ["sensor-nexus", "--strict-startup", "--port", "0"]
        with mock.patch("sys.argv", argv), mock.patch(
            "sensor_nexus.cli.create_sensor", return_value=bad
        ):
            with self.assertRaises(SystemExit) as ctx:
                main()
        self.assertIn("sensor startup check failed", str(ctx.exception.code))
        self.assertTrue(bad.closed)

    def test_non_strict_startup_continues_and_cleans_up(self) -> None:
        import contextlib
        import io

        from unittest import mock

        from sensor_nexus.cli import main
        from sensor_nexus.sensors.base import SensorError

        from tests.fake_smbus import StubSensor

        bad = StubSensor("bme280", error=SensorError("no i2c"))
        fake_server = mock.MagicMock()
        fake_server.server_address = ("127.0.0.1", 12345)
        fake_server.serve_forever.return_value = None
        argv = ["sensor-nexus", "--host", "127.0.0.1", "--port", "12345"]
        with mock.patch("sys.argv", argv), mock.patch(
            "sensor_nexus.cli.create_sensor", return_value=bad
        ), mock.patch(
            "sensor_nexus.cli.SensorNexusHTTPServer", return_value=fake_server
        ), mock.patch("signal.signal"), contextlib.redirect_stderr(io.StringIO()):
            main()  # should not raise even though sensor cannot be read
        fake_server.server_close.assert_called_once()
        self.assertTrue(bad.closed)

    def test_spi_cli_options_configure_default_sensor(self) -> None:
        import contextlib
        import io

        from unittest import mock

        from sensor_nexus.cli import main

        from tests.fake_smbus import StubSensor

        stub = StubSensor("bme280", values={"temperature_c": 25.0})
        fake_server = mock.MagicMock()
        fake_server.server_address = ("127.0.0.1", 12346)
        fake_server.serve_forever.return_value = None
        argv = [
            "sensor-nexus",
            "--interface",
            "spi",
            "--bus",
            "0",
            "--chip-select",
            "1",
            "--max-speed-hz",
            "2000000",
            "--spi-mode",
            "3",
            "--port",
            "0",
        ]
        with mock.patch("sys.argv", argv), mock.patch(
            "sensor_nexus.cli.create_sensor", return_value=stub
        ) as create_mock, mock.patch(
            "sensor_nexus.cli.SensorNexusHTTPServer", return_value=fake_server
        ), mock.patch("signal.signal"), contextlib.redirect_stderr(io.StringIO()):
            main()

        cfg_arg = create_mock.call_args[0][0]
        self.assertEqual(cfg_arg.interface, "spi")
        self.assertEqual(cfg_arg.bus, 0)
        self.assertEqual(cfg_arg.chip_select, 1)
        self.assertEqual(cfg_arg.max_speed_hz, 2_000_000)
        self.assertEqual(cfg_arg.spi_mode, 3)
        self.assertTrue(stub.closed)

    def test_invalid_spi_cli_options_exit_with_config_error(self) -> None:
        for extra in (
            ["--interface", "spi", "--address", "0x77"],
            ["--chip-select", "0"],
            ["--interface", "spi", "--spi-mode", "2"],
        ):
            with self.subTest(extra=extra):
                proc = subprocess.run(
                    [sys.executable, "-m", "sensor_nexus", *extra],
                    cwd=PROJECT_ROOT,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("Error: invalid configuration", proc.stderr)

    def test_dht11_cli_options_configure_default_sensor(self) -> None:
        import contextlib
        import io

        from unittest import mock

        from sensor_nexus.cli import main

        from tests.fake_smbus import StubSensor

        stub = StubSensor(
            "dht11",
            driver="dht11",
            values={"temperature_c": 25.0, "humidity_percent": 50.0},
        )
        fake_server = mock.MagicMock()
        fake_server.server_address = ("127.0.0.1", 12347)
        fake_server.serve_forever.return_value = None
        argv = [
            "sensor-nexus",
            "--driver",
            "dht11",
            "--pin",
            "17",
            "--gpio-chip",
            "0",
            "--port",
            "0",
        ]
        with mock.patch("sys.argv", argv), mock.patch(
            "sensor_nexus.cli.create_sensor", return_value=stub
        ) as create_mock, mock.patch(
            "sensor_nexus.cli.SensorNexusHTTPServer", return_value=fake_server
        ), mock.patch("signal.signal"), contextlib.redirect_stderr(io.StringIO()):
            main()

        cfg_arg = create_mock.call_args[0][0]
        self.assertEqual(cfg_arg.driver, "dht11")
        self.assertEqual(cfg_arg.id, "dht11")
        self.assertEqual(cfg_arg.interface, "gpio")
        self.assertEqual(cfg_arg.pin, 17)
        self.assertEqual(cfg_arg.gpio_chip, 0)
        self.assertTrue(stub.closed)

    def test_invalid_dht11_cli_options_exit_with_config_error(self) -> None:
        for extra in (
            ["--driver", "dht11"],
            ["--pin", "4"],
            ["--driver", "dht11", "--pin", "4", "--address", "0x77"],
            ["--driver", "dht11", "--pin", "4", "--chip-select", "0"],
            ["--interface", "gpio"],
            ["--driver", "dht11", "--pin", "4", "--pressure-offset", "1.0"],
        ):
            with self.subTest(extra=extra):
                proc = subprocess.run(
                    [sys.executable, "-m", "sensor_nexus", *extra],
                    cwd=PROJECT_ROOT,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("Error: invalid configuration", proc.stderr)

    def test_dht11_non_strict_startup_without_hardware_serves_health_and_503(self) -> None:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-u",
                "-m",
                "sensor_nexus",
                "--driver",
                "dht11",
                "--pin",
                "4",
                "--host",
                "127.0.0.1",
                "--port",
                "0",
            ],
            cwd=PROJECT_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            line = ""
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                line = proc.stderr.readline()
                if "listening on http://" in line:
                    break
                if proc.poll() is not None:
                    rest = proc.stderr.read()
                    self.fail(f"process exited early ({proc.returncode}): {line}{rest}")
            self.assertIn("listening on http://", line, "server did not report bound address")
            match = re.search(r"http://127\.0\.0\.1:(\d+)", line)
            self.assertIsNotNone(match, line)
            port = int(match.group(1))  # type: ignore[union-attr]

            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/v1/health", timeout=5
            ) as resp:
                self.assertEqual(resp.status, 200)

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/v1/sensors/dht11", timeout=5
                )
            try:
                self.assertEqual(ctx.exception.code, 503)
                body = json.loads(ctx.exception.read().decode("utf-8"))
                self.assertEqual(body["sensor"], "dht11")
            finally:
                ctx.exception.close()

            proc.send_signal(signal.SIGTERM)
            self.assertEqual(proc.wait(timeout=5), 0)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()

    def test_ds18b20_cli_options_configure_default_sensor(self) -> None:
        import contextlib
        import io

        from unittest import mock

        from sensor_nexus.cli import main

        from tests.fake_smbus import StubSensor

        stub = StubSensor(
            "ds18b20",
            driver="ds18b20",
            values={"temperature_c": 25.0},
        )
        fake_server = mock.MagicMock()
        fake_server.server_address = ("127.0.0.1", 12348)
        fake_server.serve_forever.return_value = None
        argv = [
            "sensor-nexus",
            "--driver",
            "ds18b20",
            "--rom",
            "28-000000123456",
            "--temp-offset",
            "0.5",
            "--port",
            "0",
        ]
        with mock.patch("sys.argv", argv), mock.patch(
            "sensor_nexus.cli.create_sensor", return_value=stub
        ) as create_mock, mock.patch(
            "sensor_nexus.cli.SensorNexusHTTPServer", return_value=fake_server
        ), mock.patch("signal.signal"), contextlib.redirect_stderr(io.StringIO()):
            main()

        cfg_arg = create_mock.call_args[0][0]
        self.assertEqual(cfg_arg.driver, "ds18b20")
        self.assertEqual(cfg_arg.id, "ds18b20")
        self.assertEqual(cfg_arg.interface, "w1")
        self.assertEqual(cfg_arg.rom, "28-000000123456")
        self.assertIsNone(cfg_arg.bus)
        self.assertIsNone(cfg_arg.address)
        self.assertEqual(cfg_arg.calibration.temp_offset, 0.5)
        self.assertTrue(stub.closed)

    def test_invalid_ds18b20_cli_options_exit_with_config_error(self) -> None:
        for extra in (
            ["--rom", "28-000000123456"],
            ["--driver", "ds18b20", "--interface", "i2c"],
            ["--driver", "ds18b20", "--address", "0x77"],
            ["--driver", "ds18b20", "--bus", "1"],
            ["--driver", "ds18b20", "--pin", "4"],
            ["--driver", "ds18b20", "--gpio-chip", "0"],
            ["--driver", "ds18b20", "--chip-select", "0"],
            ["--driver", "ds18b20", "--rom", "10-000000123456"],
            ["--driver", "ds18b20", "--humidity-offset", "1.0"],
            ["--driver", "ds18b20", "--pressure-offset", "1.0"],
            ["--driver", "ds18b20", "--altitude", "100.0"],
        ):
            with self.subTest(extra=extra):
                proc = subprocess.run(
                    [sys.executable, "-m", "sensor_nexus", *extra],
                    cwd=PROJECT_ROOT,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("Error: invalid configuration", proc.stderr)

    def test_ds18b20_non_strict_startup_without_hardware_serves_health_and_503(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "ds18b20.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "server": {"host": "127.0.0.1", "port": 0},
                        "sensors": [
                            {
                                "id": "probe1",
                                "driver": "ds18b20",
                                "rom": "28-000000000000",
                            }
                        ],
                    },
                    f,
                )
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-u",
                    "-m",
                    "sensor_nexus",
                    "--config",
                    cfg_path,
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "0",
                ],
                cwd=PROJECT_ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                line = ""
                deadline = time.monotonic() + 10.0
                while time.monotonic() < deadline:
                    line = proc.stderr.readline()
                    if "listening on http://" in line:
                        break
                    if proc.poll() is not None:
                        rest = proc.stderr.read()
                        self.fail(f"process exited early ({proc.returncode}): {line}{rest}")
                self.assertIn("listening on http://", line, "server did not report bound address")
                match = re.search(r"http://127\.0\.0\.1:(\d+)", line)
                self.assertIsNotNone(match, line)
                port = int(match.group(1))  # type: ignore[union-attr]

                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/v1/health", timeout=5
                ) as resp:
                    self.assertEqual(resp.status, 200)

                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/api/v1/sensors/probe1", timeout=5
                    )
                try:
                    self.assertEqual(ctx.exception.code, 503)
                    body = json.loads(ctx.exception.read().decode("utf-8"))
                    self.assertEqual(body["sensor"], "probe1")
                finally:
                    ctx.exception.close()

                proc.send_signal(signal.SIGTERM)
                self.assertEqual(proc.wait(timeout=5), 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                if proc.stdout:
                    proc.stdout.close()
                if proc.stderr:
                    proc.stderr.close()

    def test_lifecycle_startup_serves_and_stops_on_sigterm(self) -> None:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-u",
                "-m",
                "sensor_nexus",
                "--host",
                "127.0.0.1",
                "--port",
                "0",
            ],
            cwd=PROJECT_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            line = ""
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                line = proc.stderr.readline()
                if "listening on http://" in line:
                    break
                if proc.poll() is not None:
                    rest = proc.stderr.read()
                    self.fail(f"process exited early ({proc.returncode}): {line}{rest}")
            self.assertIn("listening on http://", line, "server did not report bound address")
            match = re.search(r"http://127\.0\.0\.1:(\d+)", line)
            self.assertIsNotNone(match, line)
            port = int(match.group(1))  # type: ignore[union-attr]

            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/v1/health", timeout=5
            ) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.loads(resp.read())["status"], "ok")

            # Non-API paths return 404; sensor itself is unreachable without I2C hardware.
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/non-api-path", timeout=5)
            try:
                self.assertEqual(ctx.exception.code, 404)
            finally:
                ctx.exception.close()

            proc.send_signal(signal.SIGTERM)
            self.assertEqual(proc.wait(timeout=5), 0)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()


if __name__ == "__main__":
    unittest.main()
