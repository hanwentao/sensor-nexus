from __future__ import annotations

import unittest

from sensor_nexus.calibration import Calibration
from sensor_nexus.config import SensorConfig
from sensor_nexus.sensors.base import SensorError
from sensor_nexus.sensors.bme280 import (
    BME280,
    BME280_REG_CONFIG,
    BME280_REG_CTRL_HUM,
    BME280_REG_CTRL_MEAS,
    CONFIG_FILTER_16,
    CTRL_HUM_1X,
    CTRL_MEAS_FORCED,
    CTRL_MEAS_SLEEP,
    BME280Sensor,
)

from tests.fake_smbus import FakeBME280Chip


class BME280DriverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.chip = FakeBME280Chip()
        self.bme = BME280(bus_id=1, address=0x77, bus_factory=self.chip.bus_factory)

    def tearDown(self) -> None:
        self.bme.close()

    def test_read_raw_plausible_values_and_keys(self) -> None:
        raw = self.bme.read_raw()
        self.assertEqual(
            set(raw), {"temperature_c", "pressure_hpa", "humidity_percent"}
        )
        # adc_t=519888 is Bosch's datasheet compensation reference vector -> 25.08 C.
        self.assertEqual(raw, {
            "temperature_c": 25.08,
            "pressure_hpa": 1006.53,
            "humidity_percent": 50.73,
        })

    def test_init_sequence_and_forced_measurement_order(self) -> None:
        self.bme.read_raw()
        first_handle = self.chip.handles[0]
        self.assertEqual(first_handle.bus_id, 1)
        regs_written = [(reg, val) for (_, reg, val) in self.chip.writes]
        self.assertEqual(
            regs_written[:4],
            [
                (BME280_REG_CTRL_MEAS, CTRL_MEAS_SLEEP),
                (BME280_REG_CTRL_HUM, CTRL_HUM_1X),
                (BME280_REG_CONFIG, CONFIG_FILTER_16),
                (BME280_REG_CTRL_HUM, CTRL_HUM_1X),
            ],
        )
        self.assertEqual(regs_written[4], (BME280_REG_CTRL_MEAS, CTRL_MEAS_FORCED))

    def test_bus_reused_and_forced_cycle_repeats(self) -> None:
        r1 = self.bme.read_raw()
        r2 = self.bme.read_raw()
        self.assertEqual(len(self.chip.handles), 1)
        forced_writes = [
            w for w in self.chip.writes if w[1] == BME280_REG_CTRL_MEAS and w[2] == CTRL_MEAS_FORCED
        ]
        self.assertEqual(len(forced_writes), 2)
        self.assertEqual(r1, r2)

    def test_temperature_increases_with_adc_t(self) -> None:
        t1 = self.bme.read_raw()["temperature_c"]
        self.chip.set_adc(adc_t=self.chip.adc_t + 5000)
        t2 = self.bme.read_raw()["temperature_c"]
        self.assertGreater(t2, t1)

    def test_pressure_changes_with_adc_p(self) -> None:
        p1 = self.bme.read_raw()["pressure_hpa"]
        self.chip.set_adc(adc_p=self.chip.adc_p - 4000)
        p2 = self.bme.read_raw()["pressure_hpa"]
        self.assertNotEqual(p1, p2)

    def test_negative_humidity_calibration_sign_extension(self) -> None:
        chip = FakeBME280Chip(calib={"H4": -350, "H5": -120, "H6": -40})
        bme = BME280(bus_factory=chip.bus_factory)
        raw = bme.read_raw()
        self.assertEqual(bme._calib["H4"], -350)
        self.assertEqual(bme._calib["H5"], -120)
        self.assertEqual(bme._calib["H6"], -40)
        self.assertTrue(0.0 <= raw["humidity_percent"] <= 100.0)
        bme.close()

    def test_custom_bus_and_address(self) -> None:
        bme = BME280(bus_id=13, address=0x76, bus_factory=self.chip.bus_factory)
        bme.read_raw()
        self.assertEqual(self.chip.handles[0].bus_id, 13)
        self.assertTrue(all(addr == 0x76 for (addr, _, _) in self.chip.writes))
        bme.close()

    def test_chip_id_mismatch_raises_and_closes_bus(self) -> None:
        bad_chip = FakeBME280Chip(chip_id=0x58)
        bme = BME280(bus_factory=bad_chip.bus_factory)
        with self.assertRaises(SensorError) as ctx:
            bme.read_raw()
        self.assertIn("unexpected chip ID 0x58", str(ctx.exception))
        self.assertTrue(bad_chip.handles)
        self.assertTrue(all(h.closed for h in bad_chip.handles))

    def test_reconnects_after_transient_io_error(self) -> None:
        self.bme.read_raw()
        self.assertEqual(len(self.chip.handles), 1)
        self.chip.fail_ops_remaining = 1
        raw = self.bme.read_raw()
        self.assertIn("temperature_c", raw)
        self.assertEqual(len(self.chip.handles), 2)
        self.assertTrue(self.chip.handles[0].closed)
        self.assertFalse(self.chip.handles[1].closed)

    def test_persistent_io_error_raises_sensor_error(self) -> None:
        self.chip.fail_ops_remaining = 100
        with self.assertRaises(SensorError):
            self.bme.read_raw()
        self.assertTrue(all(h.closed for h in self.chip.handles))

    def test_measurement_timeout_wrapped_as_sensor_error(self) -> None:
        self.chip.stuck_busy = True
        with self.assertRaises(SensorError) as ctx:
            self.bme.read_raw()
        self.assertIn("timed out", str(ctx.exception))
        self.assertTrue(all(h.closed for h in self.chip.handles))


class BME280SensorTests(unittest.TestCase):
    def test_sensor_envelope_calibration_and_describe(self) -> None:
        chip = FakeBME280Chip()
        cfg = SensorConfig(
            id="living_room",
            driver="bme280",
            bus=1,
            address=0x77,
            calibration=Calibration(temp_offset=-2.0, altitude_m=100.0, enabled=True),
        )
        sensor = BME280Sensor(cfg, bus_factory=chip.bus_factory)
        reading = sensor.read()
        self.assertEqual(reading["sensor"], "living_room")
        self.assertEqual(reading["driver"], "bme280")
        self.assertIn("T", reading["timestamp"])
        self.assertIn("pressure_sea_level_hpa", reading["values"])

        desc = sensor.describe()
        self.assertTrue(desc["available"])
        self.assertIsNone(desc["last_error"])
        self.assertEqual(desc["bus"], 1)
        self.assertEqual(desc["address"], "0x77")
        self.assertEqual(desc["calibration"]["temp_offset"], -2.0)

        chip.fail_ops_remaining = 100
        with self.assertRaises(SensorError):
            sensor.read()
        desc = sensor.describe()
        self.assertFalse(desc["available"])
        self.assertIsNotNone(desc["last_error"])
        sensor.close()


if __name__ == "__main__":
    unittest.main()
