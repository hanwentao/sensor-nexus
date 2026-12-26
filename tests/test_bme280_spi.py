from __future__ import annotations

import sys
import unittest
from unittest import mock

from sensor_nexus.calibration import Calibration
from sensor_nexus.config import SensorConfig
from sensor_nexus.sensors import create_sensor
from sensor_nexus.sensors.base import SensorError
from sensor_nexus.sensors.bme280 import (
    BME280,
    BME280_REG_CHIP_ID,
    BME280_REG_CONFIG,
    BME280_REG_CTRL_HUM,
    BME280_REG_CTRL_MEAS,
    BME280_REG_DATA,
    BME280_REG_STATUS,
    CONFIG_FILTER_16,
    CTRL_HUM_1X,
    CTRL_MEAS_FORCED,
    CTRL_MEAS_SLEEP,
    BME280Sensor,
    _default_spi_factory,
)

from tests.fake_spidev import FakeBME280SpiChip


class BME280SPIDriverTests(unittest.TestCase):
    def _make_bme(self, chip: FakeBME280SpiChip, **kwargs) -> BME280:
        kwargs.setdefault("interface", "spi")
        kwargs.setdefault("spi_factory", chip.spi_factory)
        bme = BME280(**kwargs)
        self.addCleanup(bme.close)
        return bme

    def test_spi_read_raw_matches_i2c_reference_values(self) -> None:
        chip = FakeBME280SpiChip()
        bme = self._make_bme(chip, bus_id=0, chip_select=0)
        raw = bme.read_raw()
        self.assertEqual(
            raw,
            {
                "temperature_c": 25.08,
                "pressure_hpa": 1006.53,
                "humidity_percent": 50.73,
            },
        )

    def test_spi_open_sets_mode_speed_and_bits_before_first_transfer(self) -> None:
        chip = FakeBME280SpiChip()
        bme = self._make_bme(
            chip,
            bus_id=2,
            chip_select=1,
            spi_mode=3,
            max_speed_hz=500_000,
        )
        bme.read_raw()
        handle = chip.handles[0]
        self.assertEqual((handle.bus_id, handle.chip_select), (2, 1))
        self.assertEqual(handle.mode, 3)
        self.assertEqual(handle.max_speed_hz, 500_000)
        self.assertEqual(handle.bits_per_word, 8)
        # Attribute setters perform ioctl immediately; they must precede xfer2.
        self.assertEqual(len(handle.settings_log), 3)
        self.assertEqual(
            [entry[0] for entry in handle.settings_log],
            ["mode", "max_speed_hz", "bits_per_word"],
        )

    def test_spi_default_mode_and_speed(self) -> None:
        chip = FakeBME280SpiChip()
        bme = self._make_bme(chip, bus_id=0)
        bme.read_raw()
        handle = chip.handles[0]
        self.assertEqual(handle.mode, 0)
        self.assertEqual(handle.max_speed_hz, 1_000_000)
        self.assertEqual(handle.bits_per_word, 8)
        self.assertEqual(handle.chip_select, 0)

    def test_spi_framing_command_bits_and_burst_lengths(self) -> None:
        chip = FakeBME280SpiChip()
        bme = self._make_bme(chip, bus_id=0, chip_select=0)
        bme.read_raw()

        # One single CS-low xfer2 per block: 26-byte T/P calib + 7-byte H calib + 8-byte data.
        self.assertEqual(
            len([tx for tx in chip.transactions if tx[0] == 0x88]), 1
        )
        self.assertEqual(
            len([tx for tx in chip.transactions if tx[0] == 0xE1]), 1
        )
        self.assertEqual(
            len([tx for tx in chip.transactions if tx[0] == BME280_REG_DATA]), 1
        )

        for tx in chip.transactions:
            if tx[0] & 0x80:
                # Read: command byte has bit 7 set, rest are 0x00 clock bytes, no extra dummy.
                self.assertTrue(all(b == 0x00 for b in tx[1:]), tx)
            else:
                # Write: exactly 2 bytes, bit 7 cleared on command byte.
                self.assertEqual(len(tx), 2, tx)
                self.assertTrue(
                    tx[0] in (
                        BME280_REG_CTRL_MEAS & 0x7F,
                        BME280_REG_CTRL_HUM & 0x7F,
                        BME280_REG_CONFIG & 0x7F,
                    ),
                    tx,
                )

        lengths_by_cmd = {tx[0]: len(tx) for tx in chip.transactions}
        self.assertEqual(lengths_by_cmd[BME280_REG_CHIP_ID], 2)
        self.assertEqual(lengths_by_cmd[0x88], 27)
        self.assertEqual(lengths_by_cmd[0xE1], 8)
        self.assertEqual(lengths_by_cmd[BME280_REG_STATUS], 2)
        self.assertEqual(lengths_by_cmd[BME280_REG_DATA], 9)

    def test_spi_init_and_forced_write_order(self) -> None:
        chip = FakeBME280SpiChip()
        bme = self._make_bme(chip)
        bme.read_raw()
        self.assertEqual(
            chip.register_writes[:5],
            [
                (BME280_REG_CTRL_MEAS, CTRL_MEAS_SLEEP),
                (BME280_REG_CTRL_HUM, CTRL_HUM_1X),
                (BME280_REG_CONFIG, CONFIG_FILTER_16),
                (BME280_REG_CTRL_HUM, CTRL_HUM_1X),
                (BME280_REG_CTRL_MEAS, CTRL_MEAS_FORCED),
            ],
        )

        # Second forced cycle also writes CTRL_HUM before CTRL_MEAS.
        bme.read_raw()
        forced_idx = [
            i
            for i, (reg, val) in enumerate(chip.register_writes)
            if reg == BME280_REG_CTRL_MEAS and val == CTRL_MEAS_FORCED
        ]
        self.assertEqual(len(forced_idx), 2)
        for idx in forced_idx:
            self.assertEqual(
                chip.register_writes[idx - 1],
                (BME280_REG_CTRL_HUM, CTRL_HUM_1X),
            )

    def test_spi_dummy_read_latches_interface_before_chip_id_verification(self) -> None:
        chip = FakeBME280SpiChip(invalid_first_transaction=True)
        bme = self._make_bme(chip)
        raw = bme.read_raw()
        self.assertIn("temperature_c", raw)

        # The first transaction must be a CHIP_ID dummy read, followed by a real
        # CHIP_ID read that verifies 0x60 before calibration reads.
        first_txs = chip.transactions[:4]
        self.assertEqual(first_txs[0], [BME280_REG_CHIP_ID, 0x00])
        self.assertEqual(first_txs[1], [BME280_REG_CHIP_ID, 0x00])
        self.assertEqual(first_txs[2][0], 0x88)
        chip_id_reads = [tx for tx in chip.transactions if tx[0] == BME280_REG_CHIP_ID]
        self.assertEqual(len(chip_id_reads), 2)

    def test_spi_bus_reused_across_reads(self) -> None:
        chip = FakeBME280SpiChip()
        bme = self._make_bme(chip)
        r1 = bme.read_raw()
        r2 = bme.read_raw()
        self.assertEqual(r1, r2)
        self.assertEqual(len(chip.handles), 1)

    def test_spi_busy_polls_until_measurement_ready(self) -> None:
        chip = FakeBME280SpiChip()
        chip.busy_polls_remaining = 3
        bme = self._make_bme(chip)
        bme.read_raw()
        status_reads = [tx for tx in chip.transactions if tx[0] == BME280_REG_STATUS]
        self.assertEqual(len(status_reads), 4)

    def test_forced_trigger_waits_for_measuring_startup_before_status_poll(self) -> None:
        chip = FakeBME280SpiChip()
        events: list[tuple[str, object]] = []

        def wrapped_spi_factory(bus_id: int, chip_select: int):
            handle = chip.spi_factory(bus_id, chip_select)
            orig_xfer2 = handle.xfer2

            def spy_xfer2(values: list[int]) -> list[int]:
                events.append(("xfer", list(values)))
                return orig_xfer2(values)

            handle.xfer2 = spy_xfer2
            return handle

        bme = self._make_bme(chip, spi_factory=wrapped_spi_factory)
        with mock.patch(
            "sensor_nexus.sensors.bme280.time.sleep",
            side_effect=lambda s: events.append(("sleep", s)),
        ):
            bme.read_raw()

        trigger_tx = [BME280_REG_CTRL_MEAS & 0x7F, CTRL_MEAS_FORCED]
        trigger_idx = next(
            i
            for i, ev in enumerate(events)
            if ev[0] == "xfer" and ev[1] == trigger_tx
        )
        status_idx = next(
            i
            for i in range(trigger_idx + 1, len(events))
            if events[i][0] == "xfer"
            and isinstance(events[i][1], list)
            and events[i][1][0] == BME280_REG_STATUS
        )
        sleeps_between = [
            ev[1]
            for ev in events[trigger_idx + 1 : status_idx]
            if ev[0] == "sleep"
        ]
        self.assertTrue(
            any(isinstance(s, float) and s >= 0.001 for s in sleeps_between),
            f"expected startup delay sleep before polling STATUS, got {sleeps_between}",
        )

    def test_spi_reconnects_after_transient_io_error(self) -> None:
        chip = FakeBME280SpiChip()
        bme = self._make_bme(chip)
        bme.read_raw()
        self.assertEqual(len(chip.handles), 1)
        chip.fail_ops_remaining = 1
        raw = bme.read_raw()
        self.assertIn("temperature_c", raw)
        self.assertEqual(len(chip.handles), 2)
        self.assertTrue(chip.handles[0].closed)
        self.assertFalse(chip.handles[1].closed)

    def test_spi_short_response_triggers_retry(self) -> None:
        chip = FakeBME280SpiChip()
        bme = self._make_bme(chip)
        bme.read_raw()
        handle = chip.handles[0]
        orig_xfer2 = handle.xfer2

        def short_xfer2(values):
            resp = orig_xfer2(values)
            return resp[:-1]

        handle.xfer2 = short_xfer2  # type: ignore[method-assign]
        raw = bme.read_raw()
        self.assertIn("temperature_c", raw)
        self.assertEqual(len(chip.handles), 2)
        self.assertTrue(handle.closed)

    def test_spi_persistent_io_error_raises_sensor_error_and_closes_handles(self) -> None:
        chip = FakeBME280SpiChip()
        bme = self._make_bme(chip)
        chip.fail_ops_remaining = 100
        with self.assertRaises(SensorError):
            bme.read_raw()
        self.assertTrue(chip.handles)
        self.assertTrue(all(h.closed for h in chip.handles))
        self.assertIsNone(bme._bus)

    def test_spi_chip_id_mismatch_closes_handles_and_mentions_spi(self) -> None:
        chip = FakeBME280SpiChip(chip_id=0x58)
        bme = self._make_bme(chip, bus_id=1, chip_select=2)
        with self.assertRaises(SensorError) as ctx:
            bme.read_raw()
        msg = str(ctx.exception)
        self.assertIn("unexpected chip ID 0x58", msg)
        self.assertIn("SPI", msg)
        self.assertIn("chip select 2", msg)
        self.assertTrue(chip.handles)
        self.assertTrue(all(h.closed for h in chip.handles))

    def test_spi_measurement_timeout_wrapped_as_sensor_error(self) -> None:
        chip = FakeBME280SpiChip()
        chip.stuck_busy = True
        bme = self._make_bme(chip)
        with self.assertRaises(SensorError) as ctx:
            bme.read_raw()
        self.assertIn("timed out", str(ctx.exception))
        self.assertTrue(all(h.closed for h in chip.handles))

    def test_invalid_spi_parameters_rejected(self) -> None:
        bad_kwargs = [
            {"interface": "uart"},
            {"interface": "spi", "spi_mode": 1},
            {"interface": "spi", "spi_mode": 2},
            {"interface": "spi", "spi_mode": True},
            {"interface": "spi", "max_speed_hz": 0},
            {"interface": "spi", "max_speed_hz": 10_000_001},
            {"interface": "spi", "max_speed_hz": True},
            {"interface": "spi", "chip_select": -1},
            {"interface": "spi", "chip_select": 256},
            {"interface": "spi", "chip_select": True},
            {"interface": "spi", "chip_select": "0"},
            {"interface": "spi", "max_speed_hz": "1000000"},
            {"interface": "spi", "spi_mode": None},
        ]
        for kwargs in bad_kwargs:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    BME280(spi_factory=lambda b, c: None, **kwargs)

    def test_missing_spidev_raises_runtime_error_lazily(self) -> None:
        # Importing sensor_nexus.sensors.bme280 does not import spidev; calling the
        # default SPI factory without spidev installed raises a helpful RuntimeError.
        with mock.patch.dict(sys.modules, {"spidev": None}):
            with self.assertRaises(RuntimeError) as ctx:
                _default_spi_factory(0, 0)
        self.assertIn("spidev", str(ctx.exception))
        self.assertIn("python3-spidev", str(ctx.exception))

    def test_close_is_idempotent(self) -> None:
        chip = FakeBME280SpiChip()
        bme = self._make_bme(chip)
        bme.close()
        bme.read_raw()
        bme.close()
        bme.close()
        self.assertTrue(all(h.closed for h in chip.handles))


class BME280SPISensorTests(unittest.TestCase):
    def test_sensor_envelope_calibration_describe_and_factory(self) -> None:
        chip = FakeBME280SpiChip()
        cfg = SensorConfig(
            id="outdoor_spi",
            driver="bme280",
            interface="spi",
            bus=0,
            chip_select=1,
            max_speed_hz=2_000_000,
            spi_mode=0,
            calibration=Calibration(temp_offset=-2.0, altitude_m=100.0, enabled=True),
        )
        self.assertIsInstance(create_sensor(cfg, spi_factory=chip.spi_factory), BME280Sensor)
        sensor = BME280Sensor(cfg, spi_factory=chip.spi_factory)
        self.addCleanup(sensor.close)

        # describe() must not perform I/O.
        desc_before = sensor.describe()
        self.assertEqual(chip.handles, [])
        self.assertEqual(desc_before["interface"], "spi")
        self.assertEqual(desc_before["bus"], 0)
        self.assertEqual(desc_before["chip_select"], 1)
        self.assertEqual(desc_before["max_speed_hz"], 2_000_000)
        self.assertEqual(desc_before["spi_mode"], 0)
        self.assertNotIn("address", desc_before)
        self.assertTrue(desc_before["available"])
        self.assertIsNone(desc_before["last_error"])

        reading = sensor.read()
        self.assertEqual(reading["sensor"], "outdoor_spi")
        self.assertEqual(reading["driver"], "bme280")
        self.assertIn("pressure_sea_level_hpa", reading["values"])

        chip.fail_ops_remaining = 100
        with self.assertRaises(SensorError):
            sensor.read()
        desc = sensor.describe()
        self.assertFalse(desc["available"])
        self.assertIsNotNone(desc["last_error"])
        sensor.close()
        self.assertTrue(all(h.closed for h in chip.handles))

    def test_i2c_describe_reports_interface_and_keeps_address(self) -> None:
        from tests.fake_smbus import FakeBME280Chip

        chip = FakeBME280Chip()
        cfg = SensorConfig(id="i2c0", driver="bme280", interface="i2c", bus=1, address=0x76)
        sensor = BME280Sensor(cfg, bus_factory=chip.bus_factory)
        self.addCleanup(sensor.close)
        desc = sensor.describe()
        self.assertEqual(desc["interface"], "i2c")
        self.assertEqual(desc["bus"], 1)
        self.assertEqual(desc["address"], "0x76")
        self.assertNotIn("chip_select", desc)


if __name__ == "__main__":
    unittest.main()
