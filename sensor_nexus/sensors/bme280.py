"""Bosch BME280 temperature/humidity/pressure sensor over I2C or SPI."""

from __future__ import annotations

import struct
import threading
import time
from typing import TYPE_CHECKING, Any, Callable

from ..calibration import Calibration
from .base import Sensor, SensorError

if TYPE_CHECKING:
    from ..config import SensorConfig

BME280_REG_CHIP_ID = 0xD0
BME280_CHIP_ID = 0x60
BME280_REG_CALIB_T_P = 0x88
BME280_REG_CALIB_H = 0xE1
BME280_REG_CTRL_HUM = 0xF2
BME280_REG_STATUS = 0xF3
BME280_REG_CTRL_MEAS = 0xF4
BME280_REG_CONFIG = 0xF5
BME280_REG_DATA = 0xF7

# 2x temperature oversampling, 16x pressure oversampling, forced mode
CTRL_MEAS_FORCED = (0x02 << 5) | (0x05 << 2) | 0x01
CTRL_MEAS_SLEEP = 0x00
# 1x humidity oversampling
CTRL_HUM_1X = 0x01
# IIR filter coefficient 16 (filter=0b100 at bits 4..2)
CONFIG_FILTER_16 = 0x04 << 2

# Delay after triggering forced mode before polling STATUS: the chip takes a short
# startup time (~0.3 ms observed) to assert STATUS.measuring. On fast buses like SPI
# an immediate poll can read measuring=0 and mistake stale DATA registers for done.
FORCED_STARTUP_DELAY_S = 0.002

# BME280 SPI: RW bit 7 = 1 for read, 0 for write; mode 0 or 3; max SCL 10 MHz.
BME280_SPI_READ_FLAG = 0x80
BME280_SPI_WRITE_MASK = 0x7F
BME280_SPI_MODES = (0, 3)
BME280_SPI_MAX_SPEED_LIMIT_HZ = 10_000_000
BME280_SPI_DEFAULT_MAX_SPEED_HZ = 1_000_000


def _sign_extend(value: int, bits: int) -> int:
    sign_bit = 1 << (bits - 1)
    return (value ^ sign_bit) - sign_bit


def _default_bus_factory(bus_id: int):
    try:
        import smbus2
    except ImportError as exc:
        raise RuntimeError(
            "smbus2 is not installed; on Raspberry Pi OS run: "
            "sudo apt install python3-smbus2"
        ) from exc
    return smbus2.SMBus(bus_id)


def _default_spi_factory(bus_id: int, chip_select: int):
    try:
        import spidev
    except ImportError as exc:
        raise RuntimeError(
            "spidev is not installed; on Raspberry Pi OS run: "
            "sudo apt install python3-spidev (or: pip install spidev)"
        ) from exc
    spi = spidev.SpiDev()
    try:
        spi.open(bus_id, chip_select)
    except OSError as exc:
        try:
            spi.close()
        except OSError:
            pass
        raise OSError(
            exc.errno,
            f"cannot open SPI device /dev/spidev{bus_id}.{chip_select} "
            f"(check that SPI is enabled and user has access): {exc.strerror}",
        ) from exc
    return spi


class BME280:
    """Low-level thread-safe BME280 reader using forced-mode measurements.

    Supports ``interface="i2c"`` (via ``smbus2`` and ``bus_factory(bus_id)``) and
    ``interface="spi"`` (via ``spidev`` and ``spi_factory(bus_id, chip_select)``).
    Both factories return an already-opened handle with a ``close()`` method.
    """

    def __init__(
        self,
        bus_id: int = 1,
        address: int = 0x77,
        bus_factory: Callable[[int], Any] | None = None,
        *,
        interface: str = "i2c",
        chip_select: int = 0,
        max_speed_hz: int = BME280_SPI_DEFAULT_MAX_SPEED_HZ,
        spi_mode: int = 0,
        spi_factory: Callable[[int, int], Any] | None = None,
    ) -> None:
        if interface not in ("i2c", "spi"):
            raise ValueError(
                f"unsupported BME280 interface {interface!r} (expected 'i2c' or 'spi')"
            )
        if (
            isinstance(chip_select, bool)
            or not isinstance(chip_select, int)
            or not 0 <= chip_select <= 255
        ):
            raise ValueError(f"chip_select must be an integer between 0 and 255, got {chip_select!r}")
        if (
            isinstance(max_speed_hz, bool)
            or not isinstance(max_speed_hz, int)
            or not 1 <= max_speed_hz <= BME280_SPI_MAX_SPEED_LIMIT_HZ
        ):
            raise ValueError(
                f"max_speed_hz must be between 1 and {BME280_SPI_MAX_SPEED_LIMIT_HZ}, "
                f"got {max_speed_hz!r}"
            )
        if isinstance(spi_mode, bool) or not isinstance(spi_mode, int) or spi_mode not in BME280_SPI_MODES:
            raise ValueError(f"spi_mode must be 0 or 3 for BME280, got {spi_mode!r}")

        self.interface = interface
        self.bus_id = bus_id
        self.address = address
        self.chip_select = chip_select
        self.max_speed_hz = max_speed_hz
        self.spi_mode = spi_mode
        self._bus_factory = bus_factory or _default_bus_factory
        self._spi_factory = spi_factory or _default_spi_factory
        self._lock = threading.Lock()
        self._bus = None
        self._calib: dict[str, int] | None = None

    def _open(self) -> None:
        self._close()
        if self.interface == "spi":
            bus = self._spi_factory(self.bus_id, self.chip_select)
        else:
            bus = self._bus_factory(self.bus_id)
        try:
            self._bus = bus
            if self.interface == "spi":
                bus.mode = self.spi_mode
                bus.max_speed_hz = self.max_speed_hz
                bus.bits_per_word = 8
                # First SPI transaction switches a BME280 from its power-on default
                # I2C interface to SPI; discard its result and read chip ID again.
                self._read_block(BME280_REG_CHIP_ID, 1)
            chip_id = self._read_byte(BME280_REG_CHIP_ID)
            if chip_id != BME280_CHIP_ID:
                if self.interface == "spi":
                    raise RuntimeError(
                        f"unexpected chip ID 0x{chip_id:02x} on SPI bus {self.bus_id} "
                        f"chip select {self.chip_select} (expected 0x{BME280_CHIP_ID:02x})"
                    )
                raise RuntimeError(
                    f"unexpected chip ID 0x{chip_id:02x} at bus {self.bus_id} "
                    f"address 0x{self.address:02x} (expected 0x{BME280_CHIP_ID:02x})"
                )
            self._read_calibration()
            # Configure in sleep mode as required by the datasheet.
            self._write_byte(BME280_REG_CTRL_MEAS, CTRL_MEAS_SLEEP)
            time.sleep(0.01)
            self._write_byte(BME280_REG_CTRL_HUM, CTRL_HUM_1X)
            self._write_byte(BME280_REG_CONFIG, CONFIG_FILTER_16)
        except Exception:
            try:
                bus.close()
            except OSError:
                pass
            self._bus = None
            raise

    def _read_block(self, register: int, length: int) -> list[int]:
        assert self._bus is not None
        if self.interface == "spi":
            # xfer2 holds CS low for the whole list and raises CS between calls.
            # The byte clocked in during the command byte is discarded; the next
            # `length` bytes are register data (BME280 has no post-command dummy byte).
            response = self._bus.xfer2(
                [(register | BME280_SPI_READ_FLAG) & 0xFF] + [0x00] * length
            )
            if len(response) != length + 1:
                raise OSError(
                    f"unexpected SPI read response length {len(response)} "
                    f"(expected {length + 1})"
                )
            return list(response[1:])
        return self._bus.read_i2c_block_data(self.address, register, length)

    def _read_byte(self, register: int) -> int:
        if self.interface == "spi":
            return self._read_block(register, 1)[0]
        assert self._bus is not None
        return self._bus.read_byte_data(self.address, register)

    def _write_byte(self, register: int, value: int) -> None:
        assert self._bus is not None
        if self.interface == "spi":
            self._bus.xfer2([register & BME280_SPI_WRITE_MASK, value & 0xFF])
        else:
            self._bus.write_byte_data(self.address, register, value)

    def _close(self) -> None:
        if self._bus is not None:
            try:
                self._bus.close()
            except OSError:
                pass
            self._bus = None

    def close(self) -> None:
        with self._lock:
            self._close()

    def _read_calibration(self) -> None:
        calib1 = self._read_block(BME280_REG_CALIB_T_P, 26)
        calib2 = self._read_block(BME280_REG_CALIB_H, 7)
        self._calib = {
            "T1": struct.unpack_from("<H", bytes(calib1), 0)[0],
            "T2": struct.unpack_from("<h", bytes(calib1), 2)[0],
            "T3": struct.unpack_from("<h", bytes(calib1), 4)[0],
            "P1": struct.unpack_from("<H", bytes(calib1), 6)[0],
            "P2": struct.unpack_from("<h", bytes(calib1), 8)[0],
            "P3": struct.unpack_from("<h", bytes(calib1), 10)[0],
            "P4": struct.unpack_from("<h", bytes(calib1), 12)[0],
            "P5": struct.unpack_from("<h", bytes(calib1), 14)[0],
            "P6": struct.unpack_from("<h", bytes(calib1), 16)[0],
            "P7": struct.unpack_from("<h", bytes(calib1), 18)[0],
            "P8": struct.unpack_from("<h", bytes(calib1), 20)[0],
            "P9": struct.unpack_from("<h", bytes(calib1), 22)[0],
            "H1": calib1[25],
            "H2": struct.unpack_from("<h", bytes(calib2), 0)[0],
            "H3": calib2[2],
            "H4": _sign_extend((calib2[3] << 4) | (calib2[4] & 0x0F), 12),
            "H5": _sign_extend((calib2[5] << 4) | (calib2[4] >> 4), 12),
            "H6": struct.unpack_from("<b", bytes(calib2), 6)[0],
        }

    def read_raw(self) -> dict[str, float]:
        """Read uncalibrated values as temperature_c, pressure_hpa, humidity_percent."""
        with self._lock:
            last_error: Exception | None = None
            for _ in range(2):
                try:
                    if self._bus is None:
                        self._open()
                    return self._read_once()
                except (OSError, RuntimeError, TimeoutError) as exc:
                    last_error = exc
                    self._close()
            raise SensorError(str(last_error))

    def _read_once(self) -> dict[str, float]:
        # In forced mode CTRL_HUM must be written before CTRL_MEAS on every cycle.
        self._write_byte(BME280_REG_CTRL_HUM, CTRL_HUM_1X)
        self._write_byte(BME280_REG_CTRL_MEAS, CTRL_MEAS_FORCED)
        time.sleep(FORCED_STARTUP_DELAY_S)

        deadline = time.monotonic() + 0.2
        while True:
            status = self._read_byte(BME280_REG_STATUS)
            if not (status & 0x08):
                break
            if time.monotonic() > deadline:
                raise TimeoutError("BME280 measurement timed out")
            time.sleep(0.002)

        data = self._read_block(BME280_REG_DATA, 8)
        adc_p = (data[0] << 12) | (data[1] << 4) | (data[2] >> 4)
        adc_t = (data[3] << 12) | (data[4] << 4) | (data[5] >> 4)
        adc_h = (data[6] << 8) | data[7]

        temp_c, t_fine = self._compensate_temperature(adc_t)
        pressure_pa = self._compensate_pressure(adc_p, t_fine)
        humidity = self._compensate_humidity(adc_h, t_fine)

        return {
            "temperature_c": round(temp_c, 2),
            "pressure_hpa": round(pressure_pa / 100.0, 2),
            "humidity_percent": round(humidity, 2),
        }

    def _compensate_temperature(self, adc_t: int) -> tuple[float, float]:
        assert self._calib is not None
        c = self._calib
        var1 = (adc_t / 16384.0 - c["T1"] / 1024.0) * c["T2"]
        var2 = ((adc_t / 131072.0 - c["T1"] / 8192.0) ** 2) * c["T3"]
        t_fine = var1 + var2
        return t_fine / 5120.0, t_fine

    def _compensate_pressure(self, adc_p: int, t_fine: float) -> float:
        assert self._calib is not None
        c = self._calib
        var1 = t_fine / 2.0 - 64000.0
        var2 = var1 * var1 * c["P6"] / 32768.0
        var2 = var2 + var1 * c["P5"] * 2.0
        var2 = var2 / 4.0 + c["P4"] * 65536.0
        var1 = (c["P3"] * var1 * var1 / 524288.0 + c["P2"] * var1) / 524288.0
        var1 = (1.0 + var1 / 32768.0) * c["P1"]
        if var1 == 0.0:
            return 0.0
        p = 1048576.0 - adc_p
        p = (p - var2 / 4096.0) * 6250.0 / var1
        var1 = c["P9"] * p * p / 2147483648.0
        var2 = p * c["P8"] / 32768.0
        return p + (var1 + var2 + c["P7"]) / 16.0

    def _compensate_humidity(self, adc_h: int, t_fine: float) -> float:
        assert self._calib is not None
        c = self._calib
        h = t_fine - 76800.0
        h = (adc_h - (c["H4"] * 64.0 + c["H5"] / 16384.0 * h)) * (
            c["H2"]
            / 65536.0
            * (1.0 + c["H6"] / 67108864.0 * h * (1.0 + c["H3"] / 67108864.0 * h))
        )
        h = h * (1.0 - c["H1"] * h / 524288.0)
        return min(max(h, 0.0), 100.0)


class BME280Sensor(Sensor):
    """BME280 driver plugin applying ``Calibration`` offsets."""

    driver = "bme280"

    def __init__(
        self,
        config: SensorConfig,
        *,
        bus_factory: Callable[[int], Any] | None = None,
        spi_factory: Callable[[int, int], Any] | None = None,
    ) -> None:
        super().__init__(config)
        self.calibration: Calibration = config.calibration
        interface = getattr(config, "interface", "i2c")
        self._reader = BME280(
            bus_id=config.bus,
            address=config.address,
            bus_factory=bus_factory,
            interface=interface,
            chip_select=config.chip_select if config.chip_select is not None else 0,
            max_speed_hz=(
                config.max_speed_hz
                if config.max_speed_hz is not None
                else BME280_SPI_DEFAULT_MAX_SPEED_HZ
            ),
            spi_mode=config.spi_mode if config.spi_mode is not None else 0,
            spi_factory=spi_factory,
        )

    def _read_values(self) -> dict[str, float]:
        return self.calibration.apply(self._reader.read_raw())

    def _describe_hardware(self) -> dict[str, Any]:
        if self._reader.interface == "spi":
            return {
                "interface": "spi",
                "bus": self._reader.bus_id,
                "chip_select": self._reader.chip_select,
                "max_speed_hz": self._reader.max_speed_hz,
                "spi_mode": self._reader.spi_mode,
            }
        return {
            "interface": "i2c",
            "bus": self._reader.bus_id,
            "address": f"0x{self._reader.address:02x}",
        }

    def _describe_calibration(self) -> dict[str, Any]:
        return self.calibration.describe()

    def close(self) -> None:
        with self._lock:
            self._reader.close()
