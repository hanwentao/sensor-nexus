from __future__ import annotations

import unittest

from sensor_nexus.calibration import (
    Calibration,
    compensate_rh_for_temperature,
    saturation_vapor_pressure_hpa,
    station_to_sea_level_hpa,
)


class CalibrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = {
            "temperature_c": 25.0,
            "pressure_hpa": 1013.25,
            "humidity_percent": 50.0,
        }

    def test_magnus_reference_points(self) -> None:
        self.assertAlmostEqual(saturation_vapor_pressure_hpa(0.0), 6.112, places=3)
        self.assertAlmostEqual(saturation_vapor_pressure_hpa(20.0), 23.37, places=1)

    def test_offsets_and_rounding(self) -> None:
        cal = Calibration(temp_offset=1.5, pressure_offset=-2.5, humidity_offset=3.25)
        out = cal.apply(self.raw)
        self.assertEqual(out["temperature_c"], round(25.0 + 1.5, 2))
        self.assertEqual(out["pressure_hpa"], round(1013.25 - 2.5, 2))
        self.assertNotEqual(out["humidity_percent"], 50.0 + 3.25)  # RH temp comp active

    def test_rh_compensation_direction_and_toggle(self) -> None:
        # temp_offset > 0 means true air is warmer than sensor reading:
        # same vapor pressure at higher temperature -> lower RH.
        comp = Calibration(temp_offset=2.0, rh_temp_compensation=True)
        no_comp = Calibration(temp_offset=2.0, rh_temp_compensation=False)
        rh_comp = comp.apply(self.raw)["humidity_percent"]
        rh_no_comp = no_comp.apply(self.raw)["humidity_percent"]
        self.assertLess(rh_comp, rh_no_comp)

        # temp_offset < 0 -> true air cooler -> RH rises.
        cool = Calibration(temp_offset=-2.0, rh_temp_compensation=True)
        self.assertGreater(cool.apply(self.raw)["humidity_percent"], self.raw["humidity_percent"])
        self.assertAlmostEqual(rh_no_comp, self.raw["humidity_percent"], places=2)

        rh_cooler = compensate_rh_for_temperature(40.0, 30.0, 25.0)
        self.assertGreater(rh_cooler, 40.0)

    def test_humidity_clamped_to_range(self) -> None:
        self.assertEqual(Calibration(humidity_offset=500).apply(self.raw)["humidity_percent"], 100.0)
        self.assertEqual(Calibration(humidity_offset=-500).apply(self.raw)["humidity_percent"], 0.0)
        self.assertEqual(compensate_rh_for_temperature(100.0, 30.0, 0.0), 100.0)
        self.assertEqual(compensate_rh_for_temperature(0.0, 0.0, 30.0), 0.0)

    def test_disabled_calibration_still_computes_sea_level_pressure(self) -> None:
        cal = Calibration(temp_offset=5.0, altitude_m=100.0, enabled=False)
        out = cal.apply(self.raw)
        self.assertEqual(out["temperature_c"], self.raw["temperature_c"])
        self.assertEqual(out["pressure_hpa"], self.raw["pressure_hpa"])
        self.assertEqual(out["humidity_percent"], self.raw["humidity_percent"])
        self.assertIn("pressure_sea_level_hpa", out)
        self.assertAlmostEqual(
            out["pressure_sea_level_hpa"],
            station_to_sea_level_hpa(self.raw["pressure_hpa"], 100.0),
            places=2,
        )
        self.assertGreater(out["pressure_sea_level_hpa"], out["pressure_hpa"])

    def test_disabled_without_altitude_omits_sea_level_pressure(self) -> None:
        out = Calibration(enabled=False).apply(self.raw)
        self.assertEqual(out, self.raw)

    def test_invalid_altitude_rejected_early(self) -> None:
        with self.assertRaises(ValueError):
            Calibration(altitude_m=50000.0)

    def test_temperature_humidity_only_raw_has_no_pressure_keys(self) -> None:
        raw = {"temperature_c": 25.0, "humidity_percent": 50.0}
        cal = Calibration(temp_offset=2.0, humidity_offset=3.0, pressure_offset=-9.0)
        out = cal.apply(raw)
        self.assertEqual(set(out), {"temperature_c", "humidity_percent"})
        self.assertEqual(out["temperature_c"], 27.0)
        self.assertNotEqual(out["humidity_percent"], 53.0)  # RH temp compensation

        no_comp = Calibration(
            temp_offset=2.0, humidity_offset=3.0, rh_temp_compensation=False
        )
        self.assertEqual(no_comp.apply(raw)["humidity_percent"], 53.0)

    def test_temperature_humidity_only_disabled_calibration_and_clamp(self) -> None:
        raw = {"temperature_c": 25.0, "humidity_percent": 98.0}
        disabled = Calibration(temp_offset=5.0, humidity_offset=20.0, enabled=False)
        self.assertEqual(disabled.apply(raw), raw)
        clamped = Calibration(humidity_offset=20.0, rh_temp_compensation=False)
        self.assertEqual(clamped.apply(raw)["humidity_percent"], 100.0)

    def test_altitude_without_pressure_in_raw_is_omitted_safely(self) -> None:
        cal = Calibration(altitude_m=100.0)
        out = cal.apply({"temperature_c": 25.0, "humidity_percent": 50.0})
        self.assertEqual(set(out), {"temperature_c", "humidity_percent"})


if __name__ == "__main__":
    unittest.main()
