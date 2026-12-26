from __future__ import annotations

import json
import os
import tempfile
import unittest

from sensor_nexus.config import Calibration, load_config, parse_address


class ConfigTests(unittest.TestCase):
    def _write_json(self, data) -> str:
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return path

    def test_parse_address(self) -> None:
        self.assertEqual(parse_address("0x77"), 0x77)
        self.assertEqual(parse_address("118"), 0x76)
        for bad in ("0x80", "0x02", "abc"):
            with self.assertRaises(ValueError):
                parse_address(bad)
        from sensor_nexus.config import _coerce_address

        with self.assertRaises(ValueError):
            _coerce_address(True)

    def test_defaults_without_config(self) -> None:
        cfg = load_config()
        self.assertEqual(cfg.server.host, "0.0.0.0")
        self.assertEqual(cfg.server.port, 8000)
        self.assertFalse(cfg.server.strict_startup)
        self.assertIsNone(cfg.logging.file)
        self.assertEqual(len(cfg.sensors), 1)
        s = cfg.sensors[0]
        self.assertEqual((s.id, s.driver, s.bus, s.address), ("bme280", "bme280", 1, 0x77))
        self.assertEqual(s.calibration, Calibration())

    def test_cli_overrides_default_sensor(self) -> None:
        cfg = load_config(
            host="127.0.0.1",
            port=9000,
            bus=3,
            address=0x76,
            sensor_id="office",
            temp_offset=-1.5,
            no_rh_temp_comp=True,
            altitude=50.0,
            log_file="~/test.jsonl",
            log_interval=60,
            strict_startup=True,
        )
        self.assertEqual(cfg.server.host, "127.0.0.1")
        self.assertEqual(cfg.server.port, 9000)
        self.assertTrue(cfg.server.strict_startup)
        self.assertEqual(cfg.logging.interval_seconds, 60)
        self.assertTrue(cfg.logging.file.endswith("test.jsonl"))
        s = cfg.sensors[0]
        self.assertEqual((s.id, s.bus, s.address), ("office", 3, 0x76))
        self.assertEqual(s.calibration.temp_offset, -1.5)
        self.assertFalse(s.calibration.rh_temp_compensation)
        self.assertEqual(s.calibration.altitude_m, 50.0)

    def test_multi_sensor_config_file(self) -> None:
        path = self._write_json(
            {
                "server": {"host": "0.0.0.0", "port": 8001, "strict_startup": True},
                "logging": {"file": "/tmp/sn.jsonl", "interval_seconds": 30},
                "sensors": [
                    {"id": "indoor", "driver": "bme280", "bus": 1, "address": "0x76"},
                    {
                        "id": "outdoor",
                        "driver": "bme280",
                        "bus": 1,
                        "address": "0x77",
                        "log_enabled": False,
                        "calibration": {"temp_offset": -2.5},
                    },
                ],
            }
        )
        cfg = load_config(config_path=path, port=9001)
        self.assertEqual(cfg.server.port, 9001)
        self.assertTrue(cfg.server.strict_startup)
        self.assertEqual(cfg.logging.file, "/tmp/sn.jsonl")
        self.assertEqual(cfg.logging.interval_seconds, 30)
        self.assertEqual([s.id for s in cfg.sensors], ["indoor", "outdoor"])
        self.assertEqual(cfg.sensors[0].address, 0x76)
        self.assertEqual(cfg.sensors[1].address, 0x77)
        self.assertFalse(cfg.sensors[1].log_enabled)
        self.assertEqual(cfg.sensors[1].calibration.temp_offset, -2.5)

    def test_flat_calibration_file_import(self) -> None:
        flat = {
            "temp_offset": 1.5,
            "pressure_offset": -2.5,
            "humidity_offset": 3.25,
            "rh_temp_compensation": True,
            "altitude_m": 100.0,
            "log_file": "/tmp/sensor-nexus-data.jsonl",
            "log_interval_seconds": 300,
            "enabled": False,
        }
        path = self._write_json(flat)
        for kwargs in ({"calibration_file": path}, {"config_path": path}):
            cfg = load_config(bus=1, address=0x77, **kwargs)
            self.assertEqual(cfg.logging.file, "/tmp/sensor-nexus-data.jsonl")
            self.assertEqual(cfg.logging.interval_seconds, 300)
            cal = cfg.sensors[0].calibration
            self.assertFalse(cal.enabled)
            self.assertEqual(cal.temp_offset, 1.5)
            self.assertEqual(cal.altitude_m, 100.0)

    def test_invalid_configurations_rejected(self) -> None:
        bad_docs = [
            {"sensors": []},
            {"sensors": [{"id": "a"}, {"id": "a"}]},
            {"sensors": [{"id": "bad/id"}]},
            {"sensors": [{"id": "a", "driver": "unknown"}]},
            {"sensors": [{"id": "a", "address": "0x99"}]},
            {"sensors": [{"id": "a", "adress": "0x76"}]},  # typo caught
            {"sensors": [{"id": "a", "calibration": {"unknown": 1}}]},
            {"logging": {"interval_seconds": 0}},
            {"server": {"port": 70000}},
        ]
        for doc in bad_docs:
            with self.subTest(doc=doc):
                path = self._write_json(doc)
                with self.assertRaises(ValueError):
                    load_config(config_path=path)

    def test_single_sensor_cli_flags_conflict_with_sensors_list(self) -> None:
        path = self._write_json({"sensors": [{"id": "a", "bus": 2}]})
        with self.assertRaises(ValueError):
            load_config(config_path=path, bus=3)
        cfg = load_config(config_path=path)
        self.assertEqual(cfg.sensors[0].bus, 2)

    def test_sensor_config_accepts_dict_calibration(self) -> None:
        from sensor_nexus.config import SensorConfig

        sc = SensorConfig(id="a", calibration={"temp_offset": 1.25})  # type: ignore[arg-type]
        self.assertIsInstance(sc.calibration, Calibration)
        self.assertEqual(sc.calibration.temp_offset, 1.25)


if __name__ == "__main__":
    unittest.main()
