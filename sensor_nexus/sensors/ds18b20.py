"""Maxim/Dallas DS18B20 temperature sensor over 1-Wire via kernel w1 sysfs."""

from __future__ import annotations

import os
import re
import threading
import time
from typing import TYPE_CHECKING, Any, Callable

from ..calibration import Calibration
from .base import Sensor, SensorError

if TYPE_CHECKING:
    from ..config import SensorConfig

DS18B20_FAMILY = "28"
DS18B20_DEFAULT_W1_PATH = "/sys/bus/w1/devices"
DS18B20_DEFAULT_MAX_ATTEMPTS = 3
DS18B20_DEFAULT_RETRY_DELAY_S = 0.2

# DS18B20 datasheet measuring range (-55 to +125 C) and power-on reset reading.
DS18B20_MIN_TEMP_C = -55.0
DS18B20_MAX_TEMP_C = 125.0
DS18B20_MIN_MILLIC = -55_000
DS18B20_MAX_MILLIC = 125_000
DS18B20_POWER_ON_MILLIC = 85_000

_ROM_SYSFS_RE = re.compile(r"^28-([0-9a-fA-F]{12})$")
_HEX_BYTE_RE = re.compile(r"^[0-9a-fA-F]{2}$")
_CRC_STATUS_RE = re.compile(r"\bcrc=([0-9a-fA-F]{2})\s+(YES|NO)\b", re.IGNORECASE)
_TEMP_RE = re.compile(r"(?:^|\s)t=(-?\d+)(?=\s|$)")


def normalize_ds18b20_rom(value: Any) -> str:
    """Normalize a DS18B20 ROM identifier to sysfs form ``28-xxxxxxxxxxxx``.

    Accepted inputs (case-insensitive):
    - sysfs directory name: ``28-000000123456``
    - 12 hex serial digits: ``000000123456``
    - full 16 hex digit 64-bit ROM code: ``280000001234560b`` (family ``28`` + serial + CRC)
    """
    if not isinstance(value, str):
        raise ValueError(
            f"rom must be a string like '28-000000123456', got {value!r}"
        )
    s = value.strip().lower()
    if not s:
        raise ValueError("rom must not be an empty string")

    m = _ROM_SYSFS_RE.match(s)
    if m:
        return f"{DS18B20_FAMILY}-{m.group(1)}"
    if re.fullmatch(r"[0-9a-f]{12}", s):
        return f"{DS18B20_FAMILY}-{s}"
    if re.fullmatch(r"[0-9a-f]{16}", s):
        if not s.startswith(DS18B20_FAMILY):
            raise ValueError(
                f"unsupported 1-Wire family code '{s[:2]}' in ROM {value!r} "
                f"(DS18B20 family is '{DS18B20_FAMILY}')"
            )
        return f"{DS18B20_FAMILY}-{s[2:14]}"
    if re.fullmatch(r"[0-9a-f]{2}-[0-9a-f]{12}", s):
        raise ValueError(
            f"unsupported 1-Wire family code '{s[:2]}' in ROM {value!r} "
            f"(DS18B20 family is '{DS18B20_FAMILY}')"
        )
    raise ValueError(
        f"invalid DS18B20 ROM {value!r}: expected '28-' followed by 12 hex digits "
        "(or 12 hex serial digits / 16 hex full ROM code)"
    )


def ds18b20_crc8(data: bytes) -> int:
    """Maxim/Dallas CRC-8 (reflected polynomial 0x8C, initial value 0x00)."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0x8C if crc & 1 else 0)
    return crc


def _parse_hex_bytes(part: str) -> list[int]:
    tokens = part.split()
    if len(tokens) != 9 or not all(_HEX_BYTE_RE.match(t) for t in tokens):
        raise ValueError(f"expected 9 hex bytes in w1_slave scratchpad, got {part.strip()!r}")
    return [int(t, 16) for t in tokens]


def _parse_w1_slave_millic(text: str) -> int:
    """Parse ``w1_slave`` text and return temperature in millidegrees Celsius.

    Verifies kernel CRC status (``crc=.. YES``), Maxim CRC-8 over the 9-byte
    scratchpad on line 2, and the DS18B20 -55..+125 C measuring range.
    """
    if not isinstance(text, str):
        raise ValueError("w1_slave content must be a string")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise ValueError("malformed w1_slave content: expected two lines")

    if ":" not in lines[0]:
        raise ValueError("malformed w1_slave first line: missing ':'")
    left1, right1 = lines[0].split(":", 1)
    _parse_hex_bytes(left1)

    m_crc = _CRC_STATUS_RE.search(right1)
    if not m_crc:
        raise ValueError("w1_slave first line missing 'crc=<hex> YES/NO' field")
    if m_crc.group(2).upper() != "YES":
        raise ValueError(f"w1_slave reports CRC failure ({m_crc.group(0)!r})")

    m_t = _TEMP_RE.search(lines[1])
    if not m_t:
        raise ValueError("w1_slave second line missing 't=<millicelsius>' field")
    scratch = _parse_hex_bytes(lines[1][: m_t.start()])
    computed_crc = ds18b20_crc8(bytes(scratch[:8]))
    if computed_crc != scratch[8]:
        raise ValueError(
            f"DS18B20 scratchpad CRC8 mismatch (expected {scratch[8]:#04x}, computed {computed_crc:#04x})"
        )

    millic = int(m_t.group(1), 10)
    if not DS18B20_MIN_MILLIC <= millic <= DS18B20_MAX_MILLIC:
        raise ValueError(
            f"DS18B20 temperature out of range ({DS18B20_MIN_TEMP_C}..{DS18B20_MAX_TEMP_C} C): "
            f"{millic / 1000.0:.3f} C"
        )
    return millic


def parse_w1_slave(text: str) -> float:
    """Parse ``w1_slave`` content and return temperature in degrees Celsius."""
    return _parse_w1_slave_millic(text) / 1000.0


class DS18B20:
    """Low-level thread-safe DS18B20 reader using Linux 1-Wire sysfs (``w1_therm``).

    Reads ``<w1_path>/<rom>/w1_slave``; the kernel driver triggers a fresh
    temperature conversion and waits for it on each read. ``rom`` may be omitted
    only when exactly one ``28-*`` device is present on the bus. ``sleep`` is
    injectable so tests never wait in real time between retries.
    """

    def __init__(
        self,
        rom: str | None = None,
        *,
        w1_path: str = DS18B20_DEFAULT_W1_PATH,
        max_attempts: int = DS18B20_DEFAULT_MAX_ATTEMPTS,
        retry_delay_s: float = DS18B20_DEFAULT_RETRY_DELAY_S,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.rom = normalize_ds18b20_rom(rom) if rom is not None else None
        self.last_rom: str | None = None
        if not isinstance(w1_path, str) or not w1_path.strip():
            raise ValueError(f"w1_path must be a non-empty path string, got {w1_path!r}")
        self.w1_path = os.path.abspath(os.path.expanduser(w1_path))
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
            raise ValueError("max_attempts must be an integer >= 1")
        self.max_attempts = max_attempts
        self.retry_delay_s = float(retry_delay_s)
        if self.retry_delay_s < 0:
            raise ValueError("retry_delay_s must be >= 0")
        self._sleep = sleep or time.sleep
        self._lock = threading.Lock()

    def _list_device_roms(self) -> list[str]:
        try:
            entries = os.listdir(self.w1_path)
        except OSError as exc:
            raise RuntimeError(
                f"cannot list 1-Wire sysfs directory {self.w1_path} "
                f"(is 'dtoverlay=w1-gpio' enabled and w1_therm loaded?): {exc}"
            ) from exc
        roms: set[str] = set()
        for name in entries:
            m = _ROM_SYSFS_RE.match(name)
            if m and os.path.isdir(os.path.join(self.w1_path, name)):
                roms.add(f"{DS18B20_FAMILY}-{m.group(1).lower()}")
        return sorted(roms)

    def _resolve_rom(self) -> str:
        available = self._list_device_roms()
        if self.rom is not None:
            if self.rom not in available:
                listed = ", ".join(available) if available else "none"
                raise RuntimeError(
                    f"configured DS18B20 ROM '{self.rom}' not found under {self.w1_path} "
                    f"(available DS18B20 devices: {listed}; check sensor power, 4.7k pull-up "
                    "and DATA wiring)"
                )
            return self.rom

        if not available:
            raise RuntimeError(
                f"no DS18B20 (28-*) devices found under {self.w1_path}; enable "
                "'dtoverlay=w1-gpio' in /boot/firmware/config.txt (or /boot/config.txt) "
                "and reboot, and check DATA wiring and 4.7k pull-up to 3.3V"
            )
        if len(available) > 1:
            raise RuntimeError(
                f"multiple DS18B20 devices found on 1-Wire bus ({', '.join(available)}); "
                "set 'rom' on each DS18B20 entry in config to select a specific sensor"
            )
        return available[0]

    def _read_once(self, rom: str) -> float:
        path = os.path.join(self.w1_path, rom, "w1_slave")
        try:
            with open(path, "r", encoding="ascii") as f:
                text = f.read()
        except OSError as exc:
            raise RuntimeError(f"cannot read {path}: {exc}") from exc
        millic = _parse_w1_slave_millic(text)
        if millic == DS18B20_POWER_ON_MILLIC:
            raise RuntimeError(
                "DS18B20 returned power-on reset temperature 85.0 C "
                "(conversion incomplete or sensor power interrupted)"
            )
        return millic / 1000.0

    def read_raw(self) -> dict[str, float]:
        """Read uncalibrated ``temperature_c`` from the sensor (with retries)."""
        with self._lock:
            last_error: Exception | None = None
            for attempt in range(self.max_attempts):
                try:
                    rom = self._resolve_rom()
                    temp_c = self._read_once(rom)
                    self.last_rom = rom
                    return {"temperature_c": temp_c}
                except Exception as exc:
                    last_error = exc
                    if attempt + 1 < self.max_attempts and self.retry_delay_s > 0:
                        self._sleep(self.retry_delay_s)
            target_rom = self.rom or "auto"
            raise SensorError(
                f"DS18B20 read failed (rom={target_rom}, path={self.w1_path}): {last_error}"
            ) from last_error


class DS18B20Sensor(Sensor):
    """DS18B20 driver plugin applying temperature ``Calibration`` offsets."""

    driver = "ds18b20"

    def __init__(
        self,
        config: SensorConfig,
        *,
        w1_path: str | None = None,
        bus_factory: Callable[..., Any] | None = None,
        spi_factory: Callable[..., Any] | None = None,
        gpio_factory: Callable[..., Any] | None = None,
    ) -> None:
        # bus_factory/spi_factory/gpio_factory are accepted and ignored so callers
        # using a uniform factory signature across mixed drivers never fail.
        del bus_factory, spi_factory, gpio_factory
        super().__init__(config)
        self.calibration: Calibration = config.calibration
        self._reader = DS18B20(
            rom=config.rom,
            w1_path=w1_path if w1_path is not None else DS18B20_DEFAULT_W1_PATH,
        )

    def _read_values(self) -> dict[str, float]:
        return self.calibration.apply(self._reader.read_raw())

    def _describe_hardware(self) -> dict[str, Any]:
        rom = self._reader.rom if self._reader.rom is not None else self._reader.last_rom
        return {
            "interface": "w1",
            "rom": rom,
            "w1_path": self._reader.w1_path,
        }

    def _describe_calibration(self) -> dict[str, Any]:
        return self.calibration.describe()
