"""Sensor driver registry and factory."""

from __future__ import annotations

from typing import Any, Callable

from .base import Sensor, SensorError
from .bme280 import BME280Sensor
from .dht11 import DHT11Sensor
from .ds18b20 import DS18B20Sensor

# Map driver name -> factory(SensorConfig, **non-None injected factories) -> Sensor
DRIVERS: dict[str, Callable[..., Sensor]] = {
    "bme280": BME280Sensor,
    "dht11": DHT11Sensor,
    "ds18b20": DS18B20Sensor,
}


def create_sensor(
    cfg: Any,
    *,
    bus_factory: Callable[[int], Any] | None = None,
    spi_factory: Callable[[int, int], Any] | None = None,
    gpio_factory: Callable[[int, int], Any] | None = None,
) -> Sensor:
    try:
        driver_cls = DRIVERS[cfg.driver]
    except KeyError as exc:
        supported = ", ".join(sorted(DRIVERS))
        raise ValueError(
            f"unsupported sensor driver '{cfg.driver}' (supported: {supported})"
        ) from exc
    kwargs: dict[str, Any] = {}
    if bus_factory is not None:
        kwargs["bus_factory"] = bus_factory
    if spi_factory is not None:
        kwargs["spi_factory"] = spi_factory
    if gpio_factory is not None:
        kwargs["gpio_factory"] = gpio_factory
    return driver_cls(cfg, **kwargs)


__all__ = ["DRIVERS", "Sensor", "SensorError", "create_sensor"]
