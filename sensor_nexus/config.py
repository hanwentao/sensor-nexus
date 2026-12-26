"""Configuration loading, merging and validation."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

from .calibration import Calibration
from .sensors import DRIVERS
from .sensors.ds18b20 import normalize_ds18b20_rom

_SENSOR_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")

_CALIBRATION_KEYS = {
    "temp_offset",
    "pressure_offset",
    "humidity_offset",
    "rh_temp_compensation",
    "altitude_m",
    "enabled",
}

_SENSOR_KEYS = {
    "id",
    "driver",
    "bus",
    "address",
    "log_enabled",
    "calibration",
    "options",
    "interface",
    "chip_select",
    "max_speed_hz",
    "spi_mode",
    "pin",
    "gpio_chip",
    "rom",
}

_INTERFACES = ("i2c", "spi", "gpio", "w1")
_DRIVER_INTERFACES = {
    "bme280": ("i2c", "spi"),
    "dht11": ("gpio",),
    "ds18b20": ("w1",),
}
_DRIVER_DEFAULT_INTERFACE = {
    "bme280": "i2c",
    "dht11": "gpio",
    "ds18b20": "w1",
}
_GPIO_MAX_PIN = 1023
_GPIO_MAX_CHIP = 1023
_SPI_MODES = (0, 3)
_SPI_MAX_SPEED_LIMIT_HZ = 10_000_000
_SPI_DEFAULT_MAX_SPEED_HZ = 1_000_000


def _coerce_interface(value: Any) -> str:
    if not isinstance(value, str) or value not in _INTERFACES:
        raise ValueError(
            f"interface must be 'i2c', 'spi', 'gpio' or 'w1', got {value!r}"
        )
    return value


def _coerce_gpio_int(
    value: Any, name: str, default: int | None, max_value: int
) -> int | None:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    if not 0 <= value <= max_value:
        raise ValueError(
            f"{name} must be between 0 and {max_value}, got {value}"
        )
    return value


def _coerce_optional_int(value: Any, name: str, default: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        raise ValueError(f"{name} must be an integer, not a boolean")
    try:
        return int(value, 0) if isinstance(value, str) else int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {name}: {value!r}") from exc


def _coerce_address(value: int | str) -> int:
    if isinstance(value, bool):
        raise ValueError("I2C address must be an integer, not a boolean")
    try:
        addr = int(value, 0) if isinstance(value, str) else int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid I2C address: {value!r}") from exc
    if not 0x03 <= addr <= 0x77:
        raise ValueError(f"I2C address must be between 0x03 and 0x77, got {addr:#x}")
    return addr


def _coerce_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean")
    return value


def parse_address(value: str) -> int:
    """argparse type helper for I2C addresses (decimal or 0x-prefixed hex)."""
    try:
        return _coerce_address(value)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc


def _check_unknown_keys(data: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"unknown key(s) in {where}: {', '.join(unknown)}")


def _build_calibration(data: dict[str, Any]) -> Calibration:
    _check_unknown_keys(data, _CALIBRATION_KEYS, "calibration")

    kwargs: dict[str, Any] = {}
    for key in ("temp_offset", "pressure_offset", "humidity_offset"):
        if key in data and data[key] is not None:
            kwargs[key] = float(data[key])
    if "rh_temp_compensation" in data:
        kwargs["rh_temp_compensation"] = _coerce_bool(
            data["rh_temp_compensation"], "rh_temp_compensation"
        )
    if "altitude_m" in data and data["altitude_m"] is not None:
        kwargs["altitude_m"] = float(data["altitude_m"])
    if "enabled" in data:
        kwargs["enabled"] = _coerce_bool(data["enabled"], "enabled")
    return Calibration(**kwargs)


@dataclass
class ServerConfig:
    host: str = "0.0.0.0"
    port: int = 8000
    strict_startup: bool = False

    def __post_init__(self) -> None:
        self.port = int(self.port)
        if not 0 <= self.port <= 65535:
            raise ValueError(f"port must be between 0 and 65535, got {self.port}")
        if not isinstance(self.host, str) or not self.host:
            raise ValueError("server host must be a non-empty string")
        self.strict_startup = _coerce_bool(self.strict_startup, "strict_startup")


@dataclass
class LoggingConfig:
    file: str | None = None
    interval_seconds: float = 300.0

    def __post_init__(self) -> None:
        self.interval_seconds = float(self.interval_seconds)
        if self.interval_seconds <= 0:
            raise ValueError("log interval_seconds must be greater than 0")
        if self.file is not None and not isinstance(self.file, str):
            raise ValueError("log file must be a string path or null")


@dataclass
class SensorConfig:
    id: str
    driver: str = "bme280"
    bus: int | None = None
    address: int | None = 0x77
    log_enabled: bool = True
    calibration: Calibration = field(default_factory=Calibration)
    options: dict[str, Any] = field(default_factory=dict)
    interface: str | None = None
    chip_select: int | None = None
    max_speed_hz: int | None = None
    spi_mode: int | None = None
    pin: int | None = None
    gpio_chip: int | None = None
    rom: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _SENSOR_ID_RE.match(self.id):
            raise ValueError(
                f"invalid sensor id {self.id!r}: use letters, digits, '_' or '-' only"
            )
        if not isinstance(self.driver, str) or self.driver not in DRIVERS:
            raise ValueError(
                f"unsupported sensor driver '{self.driver}' "
                f"(supported: {', '.join(sorted(DRIVERS))})"
            )
        default_interface = _DRIVER_DEFAULT_INTERFACE.get(self.driver, "i2c")
        self.interface = _coerce_interface(
            self.interface if self.interface is not None else default_interface
        )
        allowed_interfaces = _DRIVER_INTERFACES.get(self.driver, ("i2c", "spi"))
        if self.interface not in allowed_interfaces:
            raise ValueError(
                f"driver '{self.driver}' does not support interface '{self.interface}' "
                f"(expected: {', '.join(allowed_interfaces)})"
            )

        self.log_enabled = _coerce_bool(self.log_enabled, "log_enabled")
        if not isinstance(self.calibration, Calibration):
            if isinstance(self.calibration, dict):
                self.calibration = _build_calibration(self.calibration)
            else:
                raise ValueError("calibration must be a JSON object")
        if not isinstance(self.options, dict):
            raise ValueError("options must be a JSON object")

        spi_fields = {
            "chip_select": self.chip_select,
            "max_speed_hz": self.max_speed_hz,
            "spi_mode": self.spi_mode,
        }
        given_spi = sorted(k for k, v in spi_fields.items() if v is not None)
        if self.interface != "spi" and given_spi:
            raise ValueError(
                f"{', '.join(given_spi)} only apply to interface 'spi', "
                f"not interface '{self.interface}'"
            )

        if self.interface != "w1" and self.rom is not None:
            raise ValueError(
                f"rom only applies to interface 'w1' (ds18b20), not interface '{self.interface}'"
            )

        if self.interface == "gpio":
            if self.bus is not None:
                raise ValueError(
                    "bus does not apply to interface 'gpio'; use gpio_chip instead"
                )
            self.bus = None
            self.address = None
            self.pin = _coerce_gpio_int(self.pin, "pin", None, _GPIO_MAX_PIN)
            if self.pin is None:
                raise ValueError(
                    "pin is required for interface 'gpio' (BCM GPIO number)"
                )
            self.gpio_chip = _coerce_gpio_int(
                self.gpio_chip, "gpio_chip", 0, _GPIO_MAX_CHIP
            )
        elif self.interface == "w1":
            if self.bus is not None:
                raise ValueError(
                    "bus does not apply to interface 'w1'; 1-Wire bus is configured "
                    "via 'dtoverlay=w1-gpio' and sensors are selected by 'rom'"
                )
            given_gpio = sorted(
                k
                for k, v in (("pin", self.pin), ("gpio_chip", self.gpio_chip))
                if v is not None
            )
            if given_gpio:
                raise ValueError(
                    f"{', '.join(given_gpio)} only apply to interface 'gpio', "
                    "not interface 'w1' (1-Wire GPIO pin comes from the w1-gpio overlay)"
                )
            self.bus = None
            self.address = None
            self.pin = None
            self.gpio_chip = None
            self.rom = (
                normalize_ds18b20_rom(self.rom) if self.rom is not None else None
            )
        else:
            given_gpio = sorted(
                k
                for k, v in (("pin", self.pin), ("gpio_chip", self.gpio_chip))
                if v is not None
            )
            if given_gpio:
                raise ValueError(
                    f"{', '.join(given_gpio)} only apply to interface 'gpio', "
                    f"not interface '{self.interface}'"
                )
            if self.bus is None:
                self.bus = 0 if self.interface == "spi" else 1
            self.bus = int(self.bus)
            if self.bus < 0:
                raise ValueError("bus number must be >= 0")
            self.address = _coerce_address(self.address)
            if self.interface == "spi":
                cs = _coerce_optional_int(self.chip_select, "chip_select", 0)
                if not 0 <= cs <= 255:
                    raise ValueError(
                        f"chip_select must be between 0 and 255, got {cs}"
                    )
                speed = _coerce_optional_int(
                    self.max_speed_hz, "max_speed_hz", _SPI_DEFAULT_MAX_SPEED_HZ
                )
                if not 1 <= speed <= _SPI_MAX_SPEED_LIMIT_HZ:
                    raise ValueError(
                        f"max_speed_hz must be between 1 and {_SPI_MAX_SPEED_LIMIT_HZ}, got {speed}"
                    )
                mode = _coerce_optional_int(self.spi_mode, "spi_mode", 0)
                if mode not in _SPI_MODES:
                    raise ValueError(f"spi_mode must be 0 or 3, got {mode}")
                self.chip_select = cs
                self.max_speed_hz = speed
                self.spi_mode = mode

        if self.driver == "dht11" and (
            self.calibration.pressure_offset != 0
            or self.calibration.altitude_m is not None
        ):
            raise ValueError(
                "dht11 has no pressure sensor: pressure_offset must be 0 and "
                "altitude_m must be null"
            )
        if self.driver == "ds18b20" and (
            self.calibration.pressure_offset != 0
            or self.calibration.humidity_offset != 0
            or self.calibration.altitude_m is not None
        ):
            raise ValueError(
                "ds18b20 only measures temperature: pressure_offset and humidity_offset "
                "must be 0 and altitude_m must be null"
            )


@dataclass
class AppConfig:
    server: ServerConfig = field(default_factory=ServerConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    sensors: list[SensorConfig] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.sensors:
            raise ValueError("at least one sensor must be configured")
        seen: set[str] = set()
        for sensor in self.sensors:
            if sensor.id in seen:
                raise ValueError(f"duplicate sensor id '{sensor.id}'")
            seen.add(sensor.id)


def _is_flat_calibration_doc(data: dict[str, Any]) -> bool:
    return "sensors" not in data and bool(
        set(data) & (_CALIBRATION_KEYS | {"log_file", "log_interval_seconds"})
    )


def _read_json_object(path: str) -> dict[str, Any]:
    expanded = os.path.abspath(os.path.expanduser(path))
    with open(expanded, encoding="utf-8") as f:
        loaded = json.load(f)
    if not isinstance(loaded, dict):
        raise ValueError(f"{path}: top-level JSON value must be an object")
    return loaded


def load_config(
    *,
    config_path: str | None = None,
    calibration_file: str | None = None,
    host: str | None = None,
    port: int | None = None,
    strict_startup: bool = False,
    driver: str | None = None,
    sensor_id: str | None = None,
    bus: int | None = None,
    address: int | None = None,
    interface: str | None = None,
    chip_select: int | None = None,
    max_speed_hz: int | None = None,
    spi_mode: int | None = None,
    pin: int | None = None,
    gpio_chip: int | None = None,
    rom: str | None = None,
    temp_offset: float | None = None,
    pressure_offset: float | None = None,
    humidity_offset: float | None = None,
    altitude: float | None = None,
    no_rh_temp_comp: bool = False,
    no_calibration: bool = False,
    log_file: str | None = None,
    log_interval: float | None = None,
) -> AppConfig:
    """Build a validated ``AppConfig`` from file settings and CLI overrides.

    Precedence: explicit CLI options > config file > defaults.
    ``--driver``/``--bus``/``--address``/``--sensor-id``/``--interface``/``--pin``/``--rom``
    and other single-sensor CLI overrides apply to the implicit default sensor
    (BME280 by default); combining them with a config file that defines ``sensors``
    is rejected to avoid ambiguity.
    """
    doc: dict[str, Any] = {}
    if config_path:
        doc = dict(_read_json_object(config_path))
        if _is_flat_calibration_doc(doc):
            doc = {"_flat_calibration": doc}

    calibration_doc: dict[str, Any] = {}
    if calibration_file:
        cal_data = _read_json_object(calibration_file)
        _check_unknown_keys(
            cal_data,
            _CALIBRATION_KEYS | {"log_file", "log_interval_seconds"},
            f"calibration file {calibration_file}",
        )
        calibration_doc.update(cal_data)
        if "_flat_calibration" in doc:
            raise ValueError(
                "cannot combine --calibration-file with a flat calibration --config"
            )

    server_doc = doc.get("server", {})
    if not isinstance(server_doc, dict):
        raise ValueError("'server' must be a JSON object")
    _check_unknown_keys(
        server_doc, {"host", "port", "strict_startup"}, "server config"
    )
    server = ServerConfig(
        host=host if host is not None else server_doc.get("host", "0.0.0.0"),
        port=port if port is not None else server_doc.get("port", 8000),
        strict_startup=True
        if strict_startup
        else server_doc.get("strict_startup", False),
    )

    logging_doc = doc.get("logging", {})
    if not isinstance(logging_doc, dict):
        raise ValueError("'logging' must be a JSON object")
    _check_unknown_keys(logging_doc, {"file", "interval_seconds"}, "logging config")

    flat_section = doc.get("_flat_calibration", doc)
    flat_log_file = flat_section.get("log_file")
    flat_log_interval = flat_section.get("log_interval_seconds")
    cal_log_file = calibration_doc.get("log_file")
    cal_log_interval = calibration_doc.get("log_interval_seconds")

    log_interval_value = log_interval
    if log_interval_value is None:
        log_interval_value = logging_doc.get("interval_seconds")
    if log_interval_value is None:
        log_interval_value = flat_log_interval
    if log_interval_value is None:
        log_interval_value = cal_log_interval
    if log_interval_value is None:
        log_interval_value = 300.0

    log_file_value = log_file
    if log_file_value is None:
        log_file_value = logging_doc.get("file", flat_log_file)
    if log_file_value is None:
        log_file_value = cal_log_file

    logging_cfg = LoggingConfig(
        file=log_file_value,
        interval_seconds=log_interval_value,
    )

    if "sensors" in doc:
        single_sensor_overrides = any(
            v is not None
            for v in (
                driver,
                sensor_id,
                bus,
                address,
                interface,
                chip_select,
                max_speed_hz,
                spi_mode,
                pin,
                gpio_chip,
                rom,
            )
        ) or any(
            v is not None
            for v in (temp_offset, pressure_offset, humidity_offset, altitude)
        ) or no_rh_temp_comp or no_calibration
        if single_sensor_overrides:
            raise ValueError(
                "--driver/--bus/--address/--sensor-id/--interface/--pin/--gpio-chip/--rom "
                "and calibration/SPI CLI flags cannot be combined with a config file "
                "that defines 'sensors'; set them per sensor in the config file"
            )
        raw_sensors = doc["sensors"]
        if not isinstance(raw_sensors, list):
            raise ValueError("'sensors' must be a JSON array")

        sensors: list[SensorConfig] = []
        for index, entry in enumerate(raw_sensors):
            if not isinstance(entry, dict):
                raise ValueError(f"sensors[{index}] must be a JSON object")
            _check_unknown_keys(entry, _SENSOR_KEYS, f"sensors[{index}]")
            if "id" not in entry:
                raise ValueError(f"sensors[{index}] is missing required key 'id'")
            entry_driver = entry.get("driver", "bme280")
            if not isinstance(entry_driver, str) or entry_driver not in DRIVERS:
                raise ValueError(
                    f"sensors[{index}]: unsupported sensor driver {entry_driver!r}"
                )
            default_interface = _DRIVER_DEFAULT_INTERFACE.get(entry_driver, "i2c")
            entry_interface = _coerce_interface(entry.get("interface", default_interface))
            if entry_interface != "i2c" and "address" in entry:
                raise ValueError(
                    f"sensors[{index}]: 'address' is only used for I2C; "
                    f"not used with interface '{entry_interface}'"
                )
            if entry_interface not in ("i2c", "spi") and "bus" in entry:
                raise ValueError(
                    f"sensors[{index}]: 'bus' is only used for I2C/SPI; "
                    f"not used with interface '{entry_interface}'"
                )
            raw_calib = entry.get("calibration", {})
            if not isinstance(raw_calib, dict):
                raise ValueError(f"sensors[{index}].calibration must be a JSON object")
            sensors.append(
                SensorConfig(
                    id=entry["id"],
                    driver=entry_driver,
                    bus=entry.get("bus"),
                    address=entry.get("address", 0x77),
                    log_enabled=entry.get("log_enabled", True),
                    calibration=_build_calibration(raw_calib),
                    options=entry.get("options", {}),
                    interface=entry_interface,
                    chip_select=entry.get("chip_select"),
                    max_speed_hz=entry.get("max_speed_hz"),
                    spi_mode=entry.get("spi_mode"),
                    pin=entry.get("pin"),
                    gpio_chip=entry.get("gpio_chip"),
                    rom=entry.get("rom"),
                )
            )
        return AppConfig(server=server, logging=logging_cfg, sensors=sensors)

    # Implicit default sensor (BME280 unless --driver selects another driver).
    flat_cal_doc = doc.get("_flat_calibration", {})
    _check_unknown_keys(
        {k: v for k, v in flat_cal_doc.items() if k not in ("log_file", "log_interval_seconds")},
        _CALIBRATION_KEYS,
        "flat calibration config",
    )

    cal_data: dict[str, Any] = {}
    for source in (flat_cal_doc, calibration_doc):
        for key in _CALIBRATION_KEYS:
            if key in source:
                cal_data[key] = source[key]

    cli_cal_map = {
        "temp_offset": temp_offset,
        "pressure_offset": pressure_offset,
        "humidity_offset": humidity_offset,
        "altitude_m": altitude,
    }
    for key, value in cli_cal_map.items():
        if value is not None:
            cal_data[key] = value
    if no_rh_temp_comp:
        cal_data["rh_temp_compensation"] = False
    if no_calibration:
        cal_data["enabled"] = False

    effective_driver = driver if driver is not None else "bme280"
    if not isinstance(effective_driver, str) or effective_driver not in DRIVERS:
        raise ValueError(
            f"unsupported sensor driver '{effective_driver}' "
            f"(supported: {', '.join(sorted(DRIVERS))})"
        )
    default_interface = _DRIVER_DEFAULT_INTERFACE.get(effective_driver, "i2c")
    effective_interface = _coerce_interface(
        interface if interface is not None else default_interface
    )
    if effective_interface != "i2c" and address is not None:
        raise ValueError(
            f"--address is only valid for I2C sensors; cannot be used with --interface {effective_interface}"
        )

    default_sensor_id = effective_driver
    default_sensor = SensorConfig(
        id=sensor_id if sensor_id is not None else default_sensor_id,
        driver=effective_driver,
        bus=bus,
        address=address if address is not None else 0x77,
        log_enabled=True,
        calibration=_build_calibration(cal_data),
        interface=effective_interface,
        chip_select=chip_select,
        max_speed_hz=max_speed_hz,
        spi_mode=spi_mode,
        pin=pin,
        gpio_chip=gpio_chip,
        rom=rom,
    )
    return AppConfig(server=server, logging=logging_cfg, sensors=[default_sensor])
