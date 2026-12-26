"""Sensor driver registry and factory."""

from __future__ import annotations

from typing import Any, Callable

from .base import Sensor, SensorError
from .bme280 import BME280Sensor

# Map driver name -> factory(callable)(SensorConfig, bus_factory=..., spi_factory=...) -> Sensor
DRIVERS: dict[str, Callable[..., Sensor]] = {
    "bme280": BME280Sensor,
}


def create_sensor(
    cfg: Any,
    *,
    bus_factory: Callable[[int], Any] | None = None,
    spi_factory: Callable[[int, int], Any] | None = None,
) -> Sensor:
    try:
        driver_cls = DRIVERS[cfg.driver]
    except KeyError as exc:
        supported = ", ".join(sorted(DRIVERS))
        raise ValueError(
            f"unsupported sensor driver '{cfg.driver}' (supported: {supported})"
        ) from exc
    return driver_cls(cfg, bus_factory=bus_factory, spi_factory=spi_factory)


__all__ = ["DRIVERS", "Sensor", "SensorError", "create_sensor"]
