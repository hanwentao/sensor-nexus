"""Calibration offsets and environmental conversions for sensor readings."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


def saturation_vapor_pressure_hpa(temp_c: float) -> float:
    """Saturation vapor pressure over water in hPa (Magnus formula)."""
    return 6.112 * math.exp((17.62 * temp_c) / (243.12 + temp_c))


def compensate_rh_for_temperature(
    rh_percent: float, temp_meas_c: float, temp_true_c: float
) -> float:
    """Recompute RH when sensor temperature differs from true air temperature.

    Assumes water vapor partial pressure stays unchanged; avoids treating a
    temperature offset as a constant RH offset.
    """
    vapor_pressure = (rh_percent / 100.0) * saturation_vapor_pressure_hpa(temp_meas_c)
    rh_true = 100.0 * vapor_pressure / saturation_vapor_pressure_hpa(temp_true_c)
    return min(max(rh_true, 0.0), 100.0)


def station_to_sea_level_hpa(pressure_station_hpa: float, altitude_m: float) -> float:
    """Convert station pressure to sea-level pressure (QNH) using ISA formula."""
    base = 1.0 - 2.25577e-5 * altitude_m
    if base <= 0:
        raise ValueError(f"altitude out of supported range: {altitude_m}")
    return pressure_station_hpa * base ** (-5.25588)


@dataclass(frozen=True)
class Calibration:
    """Offset calibration for temperature/humidity/pressure sensors.

    ``enabled`` controls offset application and RH temperature compensation.
    ``pressure_sea_level_hpa`` is computed whenever ``altitude_m`` is set,
    independently of ``enabled``.
    """

    temp_offset: float = 0.0
    pressure_offset: float = 0.0
    humidity_offset: float = 0.0
    rh_temp_compensation: bool = True
    altitude_m: float | None = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.altitude_m is not None:
            # Validate early so an invalid altitude cannot raise during a request.
            station_to_sea_level_hpa(1013.25, self.altitude_m)

    def apply(self, raw: dict[str, Any]) -> dict[str, float]:
        """Apply offsets/conversions to whichever metrics are present in ``raw``.

        Sensors without barometric pressure (e.g. DHT11, DS18B20) omit ``pressure_hpa``;
        pressure and sea-level pressure fields are then omitted from the result.
        """
        has_temp = "temperature_c" in raw
        has_humidity = "humidity_percent" in raw
        has_pressure = "pressure_hpa" in raw

        temp_meas = float(raw["temperature_c"]) if has_temp else 0.0
        temp_true = temp_meas + self.temp_offset if (self.enabled and has_temp) else temp_meas

        humidity: float | None = None
        if has_humidity:
            humidity = float(raw["humidity_percent"])
            if self.enabled:
                if (
                    self.rh_temp_compensation
                    and self.temp_offset != 0.0
                    and has_temp
                ):
                    humidity = compensate_rh_for_temperature(humidity, temp_meas, temp_true)
                humidity = min(max(humidity + self.humidity_offset, 0.0), 100.0)

        pressure: float | None = None
        if has_pressure:
            pressure = float(raw["pressure_hpa"])
            if self.enabled:
                pressure = pressure + self.pressure_offset

        result: dict[str, float] = {}
        if has_temp:
            result["temperature_c"] = round(temp_true, 2)
        if pressure is not None:
            result["pressure_hpa"] = round(pressure, 2)
        if humidity is not None:
            result["humidity_percent"] = round(humidity, 2)
        if pressure is not None and self.altitude_m is not None:
            result["pressure_sea_level_hpa"] = round(
                station_to_sea_level_hpa(pressure, self.altitude_m), 2
            )
        return result

    def describe(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "temp_offset": self.temp_offset,
            "pressure_offset": self.pressure_offset,
            "humidity_offset": self.humidity_offset,
            "rh_temp_compensation": self.rh_temp_compensation,
            "altitude_m": self.altitude_m,
        }
