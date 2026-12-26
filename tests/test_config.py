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


class SPIConfigTests(unittest.TestCase):
    def _write_json(self, data) -> str:
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return path

    def test_spi_defaults_in_sensors_array(self) -> None:
        path = self._write_json(
            {
                "sensors": [
                    {"id": "spi_out", "driver": "bme280", "interface": "spi"},
                    {"id": "i2c_in", "driver": "bme280"},
                ]
            }
        )
        cfg = load_config(config_path=path)
        spi_s = cfg.sensors[0]
        self.assertEqual(spi_s.interface, "spi")
        self.assertEqual(spi_s.bus, 0)  # SPI bus defaults to 0, not I2C's 1
        self.assertEqual(spi_s.chip_select, 0)
        self.assertEqual(spi_s.max_speed_hz, 1_000_000)
        self.assertEqual(spi_s.spi_mode, 0)

        i2c_s = cfg.sensors[1]
        self.assertEqual(i2c_s.interface, "i2c")
        self.assertEqual(i2c_s.bus, 1)
        self.assertEqual(i2c_s.address, 0x77)
        self.assertIsNone(i2c_s.chip_select)
        self.assertIsNone(i2c_s.max_speed_hz)
        self.assertIsNone(i2c_s.spi_mode)

    def test_spi_explicit_parameters_in_sensors_array(self) -> None:
        path = self._write_json(
            {
                "sensors": [
                    {
                        "id": "spi1",
                        "interface": "spi",
                        "bus": 1,
                        "chip_select": 2,
                        "max_speed_hz": 5_000_000,
                        "spi_mode": 3,
                    }
                ]
            }
        )
        cfg = load_config(config_path=path)
        s = cfg.sensors[0]
        self.assertEqual(
            (s.interface, s.bus, s.chip_select, s.max_speed_hz, s.spi_mode),
            ("spi", 1, 2, 5_000_000, 3),
        )

    def test_spi_sensor_rejects_i2c_address_and_invalid_fields(self) -> None:
        bad_entries = [
            {"id": "a", "interface": "spi", "address": "0x77"},
            {"id": "a", "interface": "spi", "chip_select": -1},
            {"id": "a", "interface": "spi", "chip_select": 256},
            {"id": "a", "interface": "spi", "chip_select": True},
            {"id": "a", "interface": "spi", "max_speed_hz": 0},
            {"id": "a", "interface": "spi", "max_speed_hz": 10_000_001},
            {"id": "a", "interface": "spi", "spi_mode": 1},
            {"id": "a", "interface": "spi", "spi_mode": 2},
            {"id": "a", "interface": "spi", "spi_mode": True},
            {"id": "a", "interface": "spi", "chipSelect": 0},  # typo caught
            {"id": "a", "interface": "uart"},
            {"id": "a", "interface": True},
            {"id": "a", "interface": "i2c", "chip_select": 0},
            {"id": "a", "interface": "i2c", "max_speed_hz": 1_000_000},
            {"id": "a", "interface": "i2c", "spi_mode": 0},
        ]
        for entry in bad_entries:
            with self.subTest(entry=entry):
                path = self._write_json({"sensors": [entry]})
                with self.assertRaises(ValueError):
                    load_config(config_path=path)

    def test_cli_overrides_for_implicit_spi_sensor(self) -> None:
        cfg = load_config(
            interface="spi",
            bus=0,
            chip_select=1,
            max_speed_hz=500_000,
            spi_mode=3,
        )
        s = cfg.sensors[0]
        self.assertEqual(s.interface, "spi")
        self.assertEqual(
            (s.bus, s.chip_select, s.max_speed_hz, s.spi_mode),
            (0, 1, 500_000, 3),
        )

        # Default SPI bus/chip-select when only --interface spi is given.
        s2 = load_config(interface="spi").sensors[0]
        self.assertEqual((s2.interface, s2.bus, s2.chip_select), ("spi", 0, 0))

    def test_invalid_implicit_spi_cli_combinations(self) -> None:
        bad_kwargs = [
            {"interface": "spi", "address": 0x77},
            {"chip_select": 0},  # chip_select without interface="spi"
            {"max_speed_hz": 1_000_000},
            {"spi_mode": 0},
            {"interface": "i2c", "chip_select": 1},
            {"interface": "spi", "spi_mode": 2},
        ]
        for kwargs in bad_kwargs:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    load_config(**kwargs)

    def test_interface_and_spi_cli_flags_conflict_with_sensors_list(self) -> None:
        path = self._write_json({"sensors": [{"id": "a", "interface": "spi"}]})
        for kwargs in (
            {"interface": "spi"},
            {"chip_select": 0},
            {"max_speed_hz": 1_000_000},
            {"spi_mode": 0},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    load_config(config_path=path, **kwargs)


class DHT11ConfigTests(unittest.TestCase):
    def _write_json(self, data) -> str:
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return path

    def test_minimal_dht11_entry_defaults_interface_and_gpio_chip(self) -> None:
        path = self._write_json(
            {"sensors": [{"id": "dht1", "driver": "dht11", "pin": 4}]}
        )
        cfg = load_config(config_path=path)
        s = cfg.sensors[0]
        self.assertEqual(s.driver, "dht11")
        self.assertEqual(s.interface, "gpio")
        self.assertEqual(s.pin, 4)
        self.assertEqual(s.gpio_chip, 0)
        self.assertIsNone(s.bus)
        self.assertIsNone(s.address)

    def test_dht11_explicit_gpio_chip_and_mixed_bme280(self) -> None:
        path = self._write_json(
            {
                "sensors": [
                    {
                        "id": "dht1",
                        "driver": "dht11",
                        "interface": "gpio",
                        "pin": 17,
                        "gpio_chip": 2,
                        "calibration": {
                            "temp_offset": 0.5,
                            "humidity_offset": -1.5,
                            "pressure_offset": 0.0,
                            "altitude_m": None,
                        },
                    },
                    {"id": "bme1", "driver": "bme280", "address": "0x76"},
                ]
            }
        )
        cfg = load_config(config_path=path)
        dht, bme = cfg.sensors
        self.assertEqual((dht.pin, dht.gpio_chip, dht.interface), (17, 2, "gpio"))
        self.assertEqual(dht.calibration.temp_offset, 0.5)
        self.assertEqual((bme.interface, bme.bus, bme.address), ("i2c", 1, 0x76))

    def test_sensor_config_direct_dht11_without_interface(self) -> None:
        from sensor_nexus.config import SensorConfig

        sc = SensorConfig(id="d", driver="dht11", pin=22)
        self.assertEqual(sc.interface, "gpio")
        self.assertEqual(sc.gpio_chip, 0)
        self.assertIsNone(sc.address)

    def test_invalid_dht11_entries_rejected(self) -> None:
        bad_entries = [
            {"id": "d", "driver": "dht11"},  # missing pin
            {"id": "d", "driver": "dht11", "pin": True},
            {"id": "d", "driver": "dht11", "pin": 4.5},
            {"id": "d", "driver": "dht11", "pin": "4"},
            {"id": "d", "driver": "dht11", "pin": -1},
            {"id": "d", "driver": "dht11", "pin": 1024},
            {"id": "d", "driver": "dht11", "pin": 4, "gpio_chip": -1},
            {"id": "d", "driver": "dht11", "pin": 4, "gpio_chip": True},
            {"id": "d", "driver": "dht11", "pin": 4, "gpio_chip": 4.5},
            {"id": "d", "driver": "dht11", "pin": 4, "interface": "i2c"},
            {"id": "d", "driver": "dht11", "pin": 4, "interface": "spi"},
            {"id": "d", "driver": "dht11", "pin": 4, "address": "0x77"},
            {"id": "d", "driver": "dht11", "pin": 4, "bus": 0},
            {"id": "d", "driver": "dht11", "pin": 4, "chip_select": 0},
            {"id": "d", "driver": "dht11", "pin": 4, "max_speed_hz": 1_000_000},
            {"id": "d", "driver": "dht11", "pin": 4, "spi_mode": 0},
            {"id": "d", "driver": "dht11", "pin": 4, "pins": 4},  # typo unknown key
            {
                "id": "d",
                "driver": "dht11",
                "pin": 4,
                "calibration": {"altitude_m": 100.0},
            },
            {
                "id": "d",
                "driver": "dht11",
                "pin": 4,
                "calibration": {"pressure_offset": -1.0},
            },
            {"id": "b", "driver": "bme280", "pin": 4},
            {"id": "b", "driver": "bme280", "gpio_chip": 0},
            {"id": "b", "driver": "bme280", "interface": "gpio", "pin": 4},
        ]
        for entry in bad_entries:
            with self.subTest(entry=entry):
                path = self._write_json({"sensors": [entry]})
                with self.assertRaises(ValueError):
                    load_config(config_path=path)

    def test_implicit_default_dht11_via_driver_and_pin(self) -> None:
        cfg = load_config(driver="dht11", pin=4)
        s = cfg.sensors[0]
        self.assertEqual(s.id, "dht11")
        self.assertEqual(s.driver, "dht11")
        self.assertEqual(s.interface, "gpio")
        self.assertEqual(s.pin, 4)
        self.assertEqual(s.gpio_chip, 0)
        self.assertIsNone(s.bus)
        self.assertIsNone(s.address)

        s2 = load_config(
            driver="dht11",
            pin=17,
            gpio_chip=1,
            sensor_id="kitchen",
            temp_offset=0.5,
            humidity_offset=2.0,
        ).sensors[0]
        self.assertEqual((s2.id, s2.pin, s2.gpio_chip), ("kitchen", 17, 1))
        self.assertEqual(s2.calibration.temp_offset, 0.5)

    def test_invalid_implicit_dht11_and_pin_combinations(self) -> None:
        bad_kwargs = [
            {"driver": "dht11"},  # missing pin
            {"pin": 4},  # pin on implicit BME280
            {"gpio_chip": 0},  # gpio_chip on implicit BME280
            {"interface": "gpio"},  # BME280 cannot use gpio interface
            {"driver": "dht11", "pin": 4, "address": 0x77},
            {"driver": "dht11", "pin": 4, "chip_select": 0},
            {"driver": "dht11", "pin": 4, "max_speed_hz": 1000},
            {"driver": "dht11", "pin": 4, "spi_mode": 0},
            {"driver": "dht11", "pin": 4, "bus": 1},
            {"driver": "dht11", "pin": 4, "interface": "i2c"},
            {"driver": "unknown", "pin": 4},
            {"driver": "dht11", "pin": 4, "pressure_offset": 1.0},
            {"driver": "dht11", "pin": 4, "altitude": 100.0},
        ]
        for kwargs in bad_kwargs:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    load_config(**kwargs)

    def test_new_cli_flags_conflict_with_sensors_list(self) -> None:
        path = self._write_json(
            {"sensors": [{"id": "d", "driver": "dht11", "pin": 4}]}
        )
        for kwargs in (
            {"driver": "dht11"},
            {"pin": 4},
            {"gpio_chip": 0},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    load_config(config_path=path, **kwargs)


if __name__ == "__main__":
    unittest.main()
