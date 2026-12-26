from __future__ import annotations

import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest

from sensor_nexus.config import SensorConfig, load_config
from sensor_nexus.datalogger import DataLogger
from sensor_nexus.http_server import SensorNexusHTTPServer
from sensor_nexus.sensors import DRIVERS, create_sensor
from sensor_nexus.sensors.base import SensorError
from sensor_nexus.sensors.ds18b20 import (
    DS18B20,
    DS18B20Sensor,
    ds18b20_crc8,
    normalize_ds18b20_rom,
    parse_w1_slave,
)

# Verified literal w1_slave frames (CRC bytes hardcoded, not computed by the driver).
W1_25C = (
    "90 01 4b 46 7f ff 0c 10 33 : crc=33 YES\n"
    "90 01 4b 46 7f ff 0c 10 33 t=25000\n"
)
W1_21_375C = (
    "56 01 4b 46 7f ff 0c 10 7b : crc=7b YES\n"
    "56 01 4b 46 7f ff 0c 10 7b t=21375\n"
)
W1_NEG_10_5C = (
    "58 ff 4b 46 7f ff 0c 10 f9 : crc=f9 YES\n"
    "58 ff 4b 46 7f ff 0c 10 f9 t=-10500\n"
)
W1_NEG_5C = (
    "b0 ff 4b 46 7f ff 0c 10 a0 : crc=a0 YES\n"
    "b0 ff 4b 46 7f ff 0c 10 a0 t=-5000\n"
)
W1_ZERO_C = (
    "00 00 4b 46 7f ff 0c 10 c8 : crc=c8 YES\n"
    "00 00 4b 46 7f ff 0c 10 c8 t=0\n"
)
W1_MIN_C = (
    "90 fc 4b 46 7f ff 0c 10 4f : crc=4f YES\n"
    "90 fc 4b 46 7f ff 0c 10 4f t=-55000\n"
)
W1_MAX_C = (
    "d0 07 4b 46 7f ff 0c 10 f4 : crc=f4 YES\n"
    "d0 07 4b 46 7f ff 0c 10 f4 t=125000\n"
)
W1_POWER_ON_85C = (
    "50 05 4b 46 7f ff 0c 10 1c : crc=1c YES\n"
    "50 05 4b 46 7f ff 0c 10 1c t=85000\n"
)

ROM_A = "28-000000123456"
ROM_B = "28-000000abcdef"


def make_w1_frame(raw_scratch_8: bytes, millic: int, status: str = "YES") -> str:
    """Build a two-line w1_slave text for tests from 8 scratchpad bytes."""
    assert len(raw_scratch_8) == 8
    crc = ds18b20_crc8(raw_scratch_8)
    hex_bytes = " ".join(f"{b:02x}" for b in raw_scratch_8 + bytes([crc]))
    return f"{hex_bytes} : crc={crc:02x} {status}\n{hex_bytes} t={millic}\n"


class NormalizeRomTests(unittest.TestCase):
    def test_valid_formats_normalize_to_canonical_sysfs_name(self) -> None:
        cases = {
            ROM_A: ROM_A,
            "28-000000ABCDEF": ROM_B,
            "  28-000000ABCDEF\n": ROM_B,
            "000000abcdef": ROM_B,
            "000000ABCDEF": ROM_B,
            "280000001234560b": ROM_A,
            "28000000ABCDEF12": ROM_B,
            " 280000001234560B ": ROM_A,
        }
        for given, expected in cases.items():
            with self.subTest(given=given):
                self.assertEqual(normalize_ds18b20_rom(given), expected)

    def test_invalid_roms_rejected(self) -> None:
        for bad in (
            None,
            True,
            False,
            28,
            ["28-000000123456"],
            "",
            "   ",
            "28-123",
            "28-zzzzzzzzzzzz",
            "28_000000123456",
            "10-000000123456",
            "22-000000123456",
            "100000001234560b",
            "00000012345",
            "0000001234567",
            "280000001234560",
            "280000001234560b00",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    normalize_ds18b20_rom(bad)


class CrcAndParseTests(unittest.TestCase):
    def test_crc8_known_vectors(self) -> None:
        self.assertEqual(ds18b20_crc8(b""), 0x00)
        self.assertEqual(ds18b20_crc8(b"\x01"), 0x5E)
        self.assertEqual(ds18b20_crc8(bytes.fromhex("50 05 4b 46 7f ff 0c 10")), 0x1C)
        self.assertEqual(ds18b20_crc8(bytes.fromhex("90 01 4b 46 7f ff 0c 10")), 0x33)
        self.assertEqual(ds18b20_crc8(bytes.fromhex("28 00 00 00 12 34 56")), 0x0B)

    def test_parse_valid_temperatures(self) -> None:
        cases = [
            (W1_25C, 25.0),
            (W1_21_375C, 21.375),
            (W1_NEG_10_5C, -10.5),
            (W1_NEG_5C, -5.0),
            (W1_ZERO_C, 0.0),
            (W1_MIN_C, -55.0),
            (W1_MAX_C, 125.0),
            ("\n\n  " + W1_25C.replace("\n", "  \n  ") + "\n", 25.0),
        ]
        for text, expected in cases:
            with self.subTest(expected=expected):
                out = parse_w1_slave(text)
                self.assertIsInstance(out, float)
                self.assertAlmostEqual(out, expected, places=6)

    def test_rejects_crc_no_status_even_with_valid_scratchpad_crc(self) -> None:
        bad_status = make_w1_frame(bytes.fromhex("90 01 4b 46 7f ff 0c 10"), 25000, status="NO")
        with self.assertRaisesRegex(ValueError, "CRC"):
            parse_w1_slave(bad_status)

    def test_rejects_corrupted_scratchpad_byte_despite_yes_line(self) -> None:
        # Line 2 byte 0 changed 90 -> 91 (CRC byte and YES untouched) -> local CRC8 check fails.
        tampered = (
            "90 01 4b 46 7f ff 0c 10 33 : crc=33 YES\n"
            "91 01 4b 46 7f ff 0c 10 33 t=25062\n"
        )
        with self.assertRaisesRegex(ValueError, "CRC8 mismatch"):
            parse_w1_slave(tampered)

    def test_rejects_malformed_frames(self) -> None:
        bad_inputs = [
            "",
            "only one line",
            W1_25C.splitlines()[0],
            "no colon here\n90 01 4b 46 7f ff 0c 10 33 t=25000\n",
            "90 01 4b 46 7f ff 0c 10 33 : crc=33 MAYBE\n"
            "90 01 4b 46 7f ff 0c 10 33 t=25000\n",
            "90 01 4b 46 7f ff 0c 10 : crc=33 YES\n"
            "90 01 4b 46 7f ff 0c 10 33 t=25000\n",
            "90 01 4b 46 7f ff 0c gg 33 : crc=33 YES\n"
            "90 01 4b 46 7f ff 0c 10 33 t=25000\n",
            "90 01 4b 46 7f ff 0c 10 33 : crc=33 YES\n"
            "90 01 4b 46 7f ff 0c 10 33\n",
            "90 01 4b 46 7f ff 0c 10 33 : crc=33 YES\n"
            "90 01 4b 46 7f ff 0c 10 33 t=abc\n",
            "90 01 4b 46 7f ff 0c 10 33 : crc=33 YES\n"
            "90 01 4b 46 7f ff 0c 10 33 t=25.5\n",
            "90 01 4b 46 7f ff 0c 10 33 : crc=33 YES\n"
            "90 01 4b 46 7f ff 0c 10 t=25000\n",
        ]
        for text in bad_inputs:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_w1_slave(text)

    def test_rejects_out_of_range_temperature(self) -> None:
        for millic in (125001, -55001, 999999, -1000000):
            frame = make_w1_frame(bytes.fromhex("90 01 4b 46 7f ff 0c 10"), millic)
            with self.subTest(millic=millic):
                with self.assertRaisesRegex(ValueError, "out of range"):
                    parse_w1_slave(frame)


class DS18B20ReaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.w1_path = tempfile.mkdtemp(prefix="sensor-nexus-w1-test-")
        self.addCleanup(lambda: shutil.rmtree(self.w1_path, ignore_errors=True))
        self.sleeps: list[float] = []

    def _fake_sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    def _write_device(self, rom: str, content: str) -> str:
        dev_dir = os.path.join(self.w1_path, rom)
        os.makedirs(dev_dir, exist_ok=True)
        path = os.path.join(dev_dir, "w1_slave")
        with open(path, "w", encoding="ascii") as f:
            f.write(content)
        return path

    def test_auto_detect_single_ds18b20_ignores_non_28_and_non_dirs(self) -> None:
        self._write_device(ROM_A, W1_21_375C)
        # Non-DS18B20 family and non-device entries must be ignored.
        self._write_device("10-000000123456", W1_25C)
        self._write_device("w1_bus_master1", "not a sensor")
        # A bare file named like a ROM is not a device directory.
        with open(os.path.join(self.w1_path, "28-000000ffffff"), "w") as f:
            f.write("file not dir")

        reader = DS18B20(w1_path=self.w1_path, sleep=self._fake_sleep)
        self.assertEqual(reader.read_raw(), {"temperature_c": 21.375})
        self.assertEqual(reader.last_rom, ROM_A)
        self.assertEqual(self.sleeps, [])

    def test_explicit_rom_selects_among_multiple_devices(self) -> None:
        self._write_device(ROM_A, W1_25C)
        self._write_device(ROM_B, W1_NEG_10_5C)
        reader_a = DS18B20(rom=ROM_A, w1_path=self.w1_path, sleep=self._fake_sleep)
        reader_b = DS18B20(rom="28000000abcdef99", w1_path=self.w1_path, sleep=self._fake_sleep)
        self.assertEqual(reader_b.rom, ROM_B)
        self.assertEqual(reader_a.read_raw(), {"temperature_c": 25.0})
        self.assertEqual(reader_b.read_raw(), {"temperature_c": -10.5})

    def test_auto_detect_fails_cleanly_on_zero_or_multiple_devices(self) -> None:
        reader_empty = DS18B20(w1_path=self.w1_path, max_attempts=1, sleep=self._fake_sleep)
        with self.assertRaisesRegex(SensorError, "dtoverlay=w1-gpio"):
            reader_empty.read_raw()

        self._write_device(ROM_A, W1_25C)
        self._write_device(ROM_B, W1_NEG_10_5C)
        reader_multi = DS18B20(w1_path=self.w1_path, max_attempts=1, sleep=self._fake_sleep)
        with self.assertRaises(SensorError) as ctx:
            reader_multi.read_raw()
        msg = str(ctx.exception)
        self.assertIn(ROM_A, msg)
        self.assertIn(ROM_B, msg)
        self.assertIn("rom", msg)

    def test_nonexistent_w1_path_reports_helpful_error(self) -> None:
        missing = os.path.join(self.w1_path, "does-not-exist")
        reader = DS18B20(w1_path=missing, max_attempts=2, retry_delay_s=0.05, sleep=self._fake_sleep)
        with self.assertRaisesRegex(SensorError, "w1-gpio"):
            reader.read_raw()
        self.assertEqual(self.sleeps, [0.05])

    def test_missing_configured_rom_lists_available_devices(self) -> None:
        self._write_device(ROM_B, W1_25C)
        reader = DS18B20(rom=ROM_A, w1_path=self.w1_path, max_attempts=1, sleep=self._fake_sleep)
        with self.assertRaises(SensorError) as ctx:
            reader.read_raw()
        msg = str(ctx.exception)
        self.assertIn(ROM_A, msg)
        self.assertIn(ROM_B, msg)

    def test_missing_w1_slave_file_retries_and_raises_sensor_error(self) -> None:
        os.makedirs(os.path.join(self.w1_path, ROM_A), exist_ok=True)
        reader = DS18B20(
            rom=ROM_A,
            w1_path=self.w1_path,
            max_attempts=3,
            retry_delay_s=0.1,
            sleep=self._fake_sleep,
        )
        with self.assertRaises(SensorError):
            reader.read_raw()
        self.assertEqual(self.sleeps, [0.1, 0.1])

    def test_transient_crc_failure_recovers_after_retry(self) -> None:
        path = self._write_device(ROM_A, W1_25C.replace("YES", "NO"))
        calls = {"n": 0}

        def on_sleep(seconds: float) -> None:
            calls["n"] += 1
            self.sleeps.append(seconds)
            with open(path, "w", encoding="ascii") as f:
                f.write(W1_25C)

        reader = DS18B20(w1_path=self.w1_path, retry_delay_s=0.05, sleep=on_sleep)
        self.assertEqual(reader.read_raw(), {"temperature_c": 25.0})
        self.assertEqual(calls["n"], 1)
        self.assertEqual(self.sleeps, [0.05])

    def test_power_on_reset_85c_is_rejected_and_retried(self) -> None:
        path = self._write_device(ROM_A, W1_POWER_ON_85C)

        # Persistent 85.0 C fails after max_attempts.
        reader = DS18B20(
            rom=ROM_A,
            w1_path=self.w1_path,
            max_attempts=2,
            retry_delay_s=0.01,
            sleep=self._fake_sleep,
        )
        with self.assertRaisesRegex(SensorError, "power-on reset"):
            reader.read_raw()
        self.assertEqual(self.sleeps, [0.01])

        # Transient power-on reset followed by a real reading recovers.
        self.sleeps.clear()

        def on_sleep(seconds: float, path_target: str = path) -> None:
            self.sleeps.append(seconds)
            with open(path_target, "w", encoding="ascii") as f:
                f.write(W1_NEG_5C)

        reader2 = DS18B20(
            rom=ROM_A,
            w1_path=self.w1_path,
            max_attempts=3,
            retry_delay_s=0.02,
            sleep=on_sleep,
        )
        self.assertEqual(reader2.read_raw(), {"temperature_c": -5.0})
        self.assertEqual(self.sleeps, [0.02])

    def test_out_of_range_temperature_retries_then_raises(self) -> None:
        bad_range = make_w1_frame(bytes.fromhex("90 01 4b 46 7f ff 0c 10"), 130000)
        self._write_device(ROM_A, bad_range)
        reader = DS18B20(
            rom=ROM_A,
            w1_path=self.w1_path,
            max_attempts=2,
            retry_delay_s=0,
            sleep=self._fake_sleep,
        )
        with self.assertRaisesRegex(SensorError, "out of range"):
            reader.read_raw()
        self.assertEqual(self.sleeps, [])

    def test_constructor_argument_validation(self) -> None:
        with self.assertRaises(ValueError):
            DS18B20(rom="not-a-rom", w1_path=self.w1_path)
        with self.assertRaises(ValueError):
            DS18B20(w1_path="")
        for bad_attempts in (0, -1, True, 1.5):
            with self.subTest(max_attempts=bad_attempts):
                with self.assertRaises(ValueError):
                    DS18B20(w1_path=self.w1_path, max_attempts=bad_attempts)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            DS18B20(w1_path=self.w1_path, retry_delay_s=-0.1)

    def test_thread_safe_concurrent_reads(self) -> None:
        self._write_device(ROM_A, W1_25C)
        self._write_device(ROM_B, W1_NEG_10_5C)
        ra = DS18B20(rom=ROM_A, w1_path=self.w1_path)
        rb = DS18B20(rom=ROM_B, w1_path=self.w1_path)
        results: list[dict[str, float]] = []
        errors: list[Exception] = []

        def worker(reader: DS18B20, expected: float) -> None:
            try:
                for _ in range(30):
                    out = reader.read_raw()
                    self.assertAlmostEqual(out["temperature_c"], expected, places=6)
                    results.append(out)
            except Exception as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(ra, 25.0)),
            threading.Thread(target=worker, args=(ra, 25.0)),
            threading.Thread(target=worker, args=(rb, -10.5)),
            threading.Thread(target=worker, args=(rb, -10.5)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 120)


class DS18B20SensorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.w1_path = tempfile.mkdtemp(prefix="sensor-nexus-w1-sensor-test-")
        self.addCleanup(lambda: shutil.rmtree(self.w1_path, ignore_errors=True))

    def _write_device(self, rom: str, content: str) -> str:
        dev_dir = os.path.join(self.w1_path, rom)
        os.makedirs(dev_dir, exist_ok=True)
        path = os.path.join(dev_dir, "w1_slave")
        with open(path, "w", encoding="ascii") as f:
            f.write(content)
        return path

    def test_registered_and_factory_creates_ds18b20_sensor(self) -> None:
        self.assertIn("ds18b20", DRIVERS)
        cfg = SensorConfig(id="room_ds", driver="ds18b20", rom=ROM_A)
        sensor = create_sensor(cfg)
        self.assertIsInstance(sensor, DS18B20Sensor)
        # Uniform factory injection from callers with mixed drivers is accepted.
        sensor2 = create_sensor(
            cfg,
            bus_factory=lambda bus: None,
            spi_factory=lambda bus, cs: None,
            gpio_factory=lambda chip, pin: None,
        )
        self.assertIsInstance(sensor2, DS18B20Sensor)

    def test_read_envelope_and_calibration_temperature_only(self) -> None:
        self._write_device(ROM_A, W1_21_375C)  # 21.375 C
        cfg = SensorConfig(
            id="pipe_temp",
            driver="ds18b20",
            rom=ROM_A,
            calibration={"temp_offset": 0.25},
        )
        sensor = DS18B20Sensor(cfg, w1_path=self.w1_path)
        self.assertEqual(
            sensor._read_values(),
            {"temperature_c": round(21.375 + 0.25, 2)},
        )
        reading = sensor.read()
        self.assertEqual(reading["sensor"], "pipe_temp")
        self.assertEqual(reading["driver"], "ds18b20")
        self.assertIn("timestamp", reading)
        self.assertEqual(set(reading["values"]), {"temperature_c"})
        self.assertEqual(reading["values"], {"temperature_c": 21.62})
        self.assertNotIn("humidity_percent", reading["values"])
        self.assertNotIn("pressure_hpa", reading["values"])
        self.assertNotIn("pressure_sea_level_hpa", reading["values"])

    def test_describe_does_no_io_and_caches_resolved_rom(self) -> None:
        missing_path = os.path.join(self.w1_path, "missing")
        cfg = SensorConfig(id="auto_ds", driver="ds18b20")
        sensor = DS18B20Sensor(cfg, w1_path=missing_path)
        desc = sensor.describe()
        self.assertEqual(desc["driver"], "ds18b20")
        self.assertEqual(desc["interface"], "w1")
        self.assertIsNone(desc["rom"])
        self.assertEqual(desc["w1_path"], missing_path)
        self.assertTrue(desc["available"])
        self.assertIsNone(desc["last_error"])
        self.assertEqual(desc["calibration"]["pressure_offset"], 0.0)
        self.assertIsNone(desc["calibration"]["altitude_m"])

        # Failure marks available=False and last_error without raising from describe().
        with self.assertRaises(SensorError):
            sensor.read()
        desc_after_fail = sensor.describe()
        self.assertFalse(desc_after_fail["available"])
        self.assertIsNotNone(desc_after_fail["last_error"])
        self.assertIsNone(desc_after_fail["last_read_at"])

        # Auto-detect ROM appears in describe() after a successful read, even after files vanish.
        self._write_device(ROM_B, W1_25C)
        cfg_auto = SensorConfig(id="auto2", driver="ds18b20")
        sensor_auto = DS18B20Sensor(cfg_auto, w1_path=self.w1_path)
        sensor_auto.read()
        self.assertEqual(sensor_auto.describe()["rom"], ROM_B)
        shutil.rmtree(os.path.join(self.w1_path, ROM_B))
        self.assertEqual(sensor_auto.describe()["rom"], ROM_B)
        self.assertTrue(sensor_auto.describe()["available"])
        sensor.close()  # no-op, must not raise


class DS18B20HttpAndLoggerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.w1_path = tempfile.mkdtemp(prefix="sensor-nexus-w1-http-test-")
        self.tmpdir = tempfile.mkdtemp(prefix="sensor-nexus-ds-log-test-")
        self.addCleanup(lambda: shutil.rmtree(self.w1_path, ignore_errors=True))
        self.addCleanup(lambda: shutil.rmtree(self.tmpdir, ignore_errors=True))
        self.servers: list[SensorNexusHTTPServer] = []
        self.addCleanup(self._stop_servers)

    def _stop_servers(self) -> None:
        for s in self.servers:
            s.shutdown()
            s.server_close()

    def _write_device(self, rom: str, content: str) -> None:
        dev_dir = os.path.join(self.w1_path, rom)
        os.makedirs(dev_dir, exist_ok=True)
        with open(os.path.join(dev_dir, "w1_slave"), "w", encoding="ascii") as f:
            f.write(content)

    def _start_server(self, sensors, log_file=None) -> SensorNexusHTTPServer:
        server = SensorNexusHTTPServer(
            ("127.0.0.1", 0), sensors, access_log=False, log_file=log_file
        )
        self.servers.append(server)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server

    def _get_json(self, server: SensorNexusHTTPServer, path: str):
        host, port = server.server_address[:2]
        conn = http.client.HTTPConnection(host, port, timeout=5)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body
        finally:
            conn.close()

    def test_http_single_batch_503_and_history_end_to_end(self) -> None:
        self._write_device(ROM_A, W1_25C)
        cfg = SensorConfig(id="ds_probe", driver="ds18b20", rom=ROM_A)
        ds = DS18B20Sensor(cfg, w1_path=self.w1_path)
        from tests.fake_smbus import StubSensor

        bme = StubSensor(
            "bme_probe",
            driver="bme280",
            values={"temperature_c": 25.1, "humidity_percent": 50.0, "pressure_hpa": 1013.25},
        )
        log_path = os.path.join(self.tmpdir, "data.jsonl")
        logger = DataLogger([ds, bme], log_path, interval_seconds=3600)
        logger.start()
        try:
            server = self._start_server([ds, bme], log_file=log_path)

            status, body = self._get_json(server, "/api/v1/sensors/ds_probe")
            self.assertEqual(status, 200)
            self.assertEqual(body["driver"], "ds18b20")
            self.assertEqual(body["values"], {"temperature_c": 25.0})

            status, info = self._get_json(server, "/api/v1/sensors")
            self.assertEqual(status, 200)
            ds_info = next(s for s in info["sensors"] if s["id"] == "ds_probe")
            self.assertEqual(ds_info["interface"], "w1")
            self.assertEqual(ds_info["rom"], ROM_A)
            self.assertNotIn("address", ds_info)
            self.assertNotIn("bus", ds_info)
            self.assertNotIn("pin", ds_info)
            self.assertTrue(ds_info["available"])

            # Break the sensor (CRC NO) -> single returns 503, batch partial 200.
            self._write_device(ROM_A, W1_25C.replace("YES", "NO"))
            status, err = self._get_json(server, "/api/v1/sensors/ds_probe")
            self.assertEqual(status, 503)
            self.assertEqual(err["sensor"], "ds_probe")
            self.assertIn("error", err)

            status, batch = self._get_json(server, "/api/v1/readings")
            self.assertEqual(status, 200)
            self.assertEqual([r["sensor"] for r in batch["readings"]], ["bme_probe"])
            self.assertEqual([e["sensor"] for e in batch["errors"]], ["ds_probe"])
        finally:
            logger.stop()

        status, hist = self._get_json(
            server, "/api/v1/history?sensor=ds_probe&start=0&end=4102444800"
        )
        self.assertEqual(status, 200)
        self.assertTrue(hist["enabled"])
        self.assertIn("ds_probe", hist["series"])
        self.assertGreaterEqual(len(hist["series"]["ds_probe"]), 1)
        self.assertEqual(
            hist["series"]["ds_probe"][0]["values"], {"temperature_c": 25.0}
        )


class DS18B20ConfigTests(unittest.TestCase):
    def _write_json(self, data) -> str:
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return path

    def test_defaults_and_rom_normalization_in_sensors_array(self) -> None:
        path = self._write_json(
            {
                "sensors": [
                    {"id": "t1", "driver": "ds18b20"},
                    {
                        "id": "t2",
                        "driver": "ds18b20",
                        "interface": "w1",
                        "rom": "28000000ABCDEF99",
                    },
                    {"id": "bme", "driver": "bme280"},
                    {"id": "dht", "driver": "dht11", "pin": 17},
                ]
            }
        )
        cfg = load_config(config_path=path)
        t1, t2, bme, dht = cfg.sensors
        self.assertEqual(t1.interface, "w1")
        self.assertEqual(t1.driver, "ds18b20")
        self.assertIsNone(t1.rom)
        self.assertIsNone(t1.bus)
        self.assertIsNone(t1.address)
        self.assertIsNone(t1.pin)
        self.assertIsNone(t1.gpio_chip)
        self.assertIsNone(t1.chip_select)
        self.assertIsNone(t1.max_speed_hz)
        self.assertIsNone(t1.spi_mode)
        self.assertEqual(t2.rom, ROM_B)
        self.assertEqual((bme.interface, bme.bus), ("i2c", 1))
        self.assertEqual(dht.interface, "gpio")

        direct = SensorConfig(id="t3", driver="ds18b20")
        self.assertEqual(direct.interface, "w1")
        self.assertIsNone(direct.rom)

    def test_zero_pressure_humidity_and_null_altitude_allowed(self) -> None:
        cfg = load_config(
            driver="ds18b20",
            pressure_offset=0.0,
            humidity_offset=0.0,
            altitude=None,
            temp_offset=-0.5,
        )
        s = cfg.sensors[0]
        self.assertEqual(s.id, "ds18b20")
        self.assertEqual(s.driver, "ds18b20")
        self.assertEqual(s.interface, "w1")
        self.assertIsNone(s.rom)
        self.assertIsNone(s.bus)
        self.assertIsNone(s.address)
        self.assertEqual(s.calibration.temp_offset, -0.5)

    def test_implicit_ds18b20_with_rom_and_interface_w1(self) -> None:
        cfg = load_config(
            driver="ds18b20",
            interface="w1",
            rom="000000123456",
            sensor_id="outdoor_probe",
            temp_offset=0.5,
        )
        s = cfg.sensors[0]
        self.assertEqual(s.id, "outdoor_probe")
        self.assertEqual(s.rom, ROM_A)
        self.assertEqual(s.calibration.temp_offset, 0.5)

    def test_invalid_ds18b20_entries_rejected(self) -> None:
        bad_entries = [
            {"id": "t", "driver": "ds18b20", "interface": "i2c"},
            {"id": "t", "driver": "ds18b20", "interface": "spi"},
            {"id": "t", "driver": "ds18b20", "interface": "gpio"},
            {"id": "t", "driver": "ds18b20", "bus": 0},
            {"id": "t", "driver": "ds18b20", "bus": None},
            {"id": "t", "driver": "ds18b20", "address": "0x77"},
            {"id": "t", "driver": "ds18b20", "address": None},
            {"id": "t", "driver": "ds18b20", "pin": 4},
            {"id": "t", "driver": "ds18b20", "gpio_chip": 0},
            {"id": "t", "driver": "ds18b20", "chip_select": 0},
            {"id": "t", "driver": "ds18b20", "max_speed_hz": 1_000_000},
            {"id": "t", "driver": "ds18b20", "spi_mode": 0},
            {"id": "t", "driver": "ds18b20", "rom": 123},
            {"id": "t", "driver": "ds18b20", "rom": True},
            {"id": "t", "driver": "ds18b20", "rom": "10-000000123456"},
            {"id": "t", "driver": "ds18b20", "rom": "28-xyz"},
            {"id": "t", "driver": "ds18b20", "roms": ROM_A},
            {
                "id": "t",
                "driver": "ds18b20",
                "calibration": {"pressure_offset": 1.0},
            },
            {
                "id": "t",
                "driver": "ds18b20",
                "calibration": {"humidity_offset": 1.0},
            },
            {
                "id": "t",
                "driver": "ds18b20",
                "calibration": {"altitude_m": 100.0},
            },
            {"id": "b", "driver": "bme280", "rom": ROM_A},
            {"id": "b", "driver": "bme280", "interface": "w1"},
            {"id": "d", "driver": "dht11", "pin": 4, "rom": ROM_A},
        ]
        for entry in bad_entries:
            with self.subTest(entry=entry):
                path = self._write_json({"sensors": [entry]})
                with self.assertRaises(ValueError):
                    load_config(config_path=path)

    def test_invalid_implicit_ds18b20_kwargs_rejected(self) -> None:
        bad_kwargs = [
            {"rom": ROM_A},  # rom on implicit BME280
            {"interface": "w1"},  # w1 on implicit BME280
            {"driver": "ds18b20", "bus": 1},
            {"driver": "ds18b20", "address": 0x77},
            {"driver": "ds18b20", "pin": 4},
            {"driver": "ds18b20", "gpio_chip": 0},
            {"driver": "ds18b20", "chip_select": 0},
            {"driver": "ds18b20", "max_speed_hz": 1_000_000},
            {"driver": "ds18b20", "spi_mode": 0},
            {"driver": "ds18b20", "interface": "i2c"},
            {"driver": "ds18b20", "interface": "spi"},
            {"driver": "ds18b20", "interface": "gpio"},
            {"driver": "ds18b20", "pressure_offset": 1.0},
            {"driver": "ds18b20", "humidity_offset": 1.0},
            {"driver": "ds18b20", "altitude": 100.0},
            {"driver": "ds18b20", "rom": "11-000000123456"},
        ]
        for kwargs in bad_kwargs:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    load_config(**kwargs)

    def test_flat_calibration_with_pressure_humidity_or_altitude_rejected(self) -> None:
        for cal in (
            {"pressure_offset": -1.0},
            {"humidity_offset": 2.0},
            {"altitude_m": 100.0},
        ):
            path = self._write_json(cal)
            for kwargs in (
                {"calibration_file": path},
                {"config_path": path},
            ):
                with self.subTest(cal=cal, kwargs=kwargs):
                    with self.assertRaises(ValueError):
                        load_config(driver="ds18b20", **kwargs)

        # Temp-only flat calibration works on implicit DS18B20.
        good_cal = self._write_json({"temp_offset": 1.25, "enabled": False})
        cfg = load_config(driver="ds18b20", calibration_file=good_cal)
        self.assertEqual(cfg.sensors[0].calibration.temp_offset, 1.25)
        self.assertFalse(cfg.sensors[0].calibration.enabled)

    def test_ds18b20_cli_flags_conflict_with_sensors_array(self) -> None:
        path = self._write_json(
            {"sensors": [{"id": "t", "driver": "ds18b20", "rom": ROM_A}]}
        )
        for kwargs in (
            {"driver": "ds18b20"},
            {"rom": ROM_B},
            {"interface": "w1"},
            {"humidity_offset": 1.0},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    load_config(config_path=path, **kwargs)


if __name__ == "__main__":
    unittest.main()
