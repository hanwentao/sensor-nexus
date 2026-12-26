"""Configuration loading, merging and validation."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

from .calibration import Calibration
from .sensors import DRIVERS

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
}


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
    bus: int = 1
    address: int = 0x77
    log_enabled: bool = True
    calibration: Calibration = field(default_factory=Calibration)
    options: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _SENSOR_ID_RE.match(self.id):
            raise ValueError(
                f"invalid sensor id {self.id!r}: use letters, digits, '_' or '-' only"
            )
        if self.driver not in DRIVERS:
            raise ValueError(
                f"unsupported sensor driver '{self.driver}' "
                f"(supported: {', '.join(sorted(DRIVERS))})"
            )
        self.bus = int(self.bus)
        if self.bus < 0:
            raise ValueError("bus number must be >= 0")
        self.address = _coerce_address(self.address)
        self.log_enabled = _coerce_bool(self.log_enabled, "log_enabled")
        if not isinstance(self.calibration, Calibration):
            if isinstance(self.calibration, dict):
                self.calibration = _build_calibration(self.calibration)
            else:
                raise ValueError("calibration must be a JSON object")
        if not isinstance(self.options, dict):
            raise ValueError("options must be a JSON object")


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
    sensor_id: str | None = None,
    bus: int | None = None,
    address: int | None = None,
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
    ``--bus``/``--address``/``--sensor-id`` and calibration CLI overrides apply to
    the implicit default BME280 sensor; combining them with a config file that
    defines ``sensors`` is rejected to avoid ambiguity.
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
            v is not None for v in (sensor_id, bus, address)
        ) or any(
            v is not None
            for v in (temp_offset, pressure_offset, humidity_offset, altitude)
        ) or no_rh_temp_comp or no_calibration
        if single_sensor_overrides:
            raise ValueError(
                "--bus/--address/--sensor-id and calibration CLI flags cannot be "
                "combined with a config file that defines 'sensors'; set them per "
                "sensor in the config file"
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
            raw_calib = entry.get("calibration", {})
            if not isinstance(raw_calib, dict):
                raise ValueError(f"sensors[{index}].calibration must be a JSON object")
            sensors.append(
                SensorConfig(
                    id=entry["id"],
                    driver=entry.get("driver", "bme280"),
                    bus=entry.get("bus", 1),
                    address=entry.get("address", 0x77),
                    log_enabled=entry.get("log_enabled", True),
                    calibration=_build_calibration(raw_calib),
                    options=entry.get("options", {}),
                )
            )
        return AppConfig(server=server, logging=logging_cfg, sensors=sensors)

    # Implicit default BME280 sensor.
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

    default_sensor = SensorConfig(
        id=sensor_id if sensor_id is not None else "bme280",
        driver="bme280",
        bus=bus if bus is not None else 1,
        address=address if address is not None else 0x77,
        log_enabled=True,
        calibration=_build_calibration(cal_data),
    )
    return AppConfig(server=server, logging=logging_cfg, sensors=[default_sensor])
