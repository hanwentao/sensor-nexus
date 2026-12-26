"""In-memory fake of smbus2.SMBus simulating a BME280 chip."""

from __future__ import annotations

import struct
from typing import Any

DEFAULT_CALIB = {
    "T1": 27504,
    "T2": 26435,
    "T3": -1000,
    "P1": 36477,
    "P2": -10685,
    "P3": 3024,
    "P4": 2855,
    "P5": 140,
    "P6": -7,
    "P7": 15500,
    "P8": -14600,
    "P9": 6000,
    "H1": 75,
    "H2": 362,
    "H3": 0,
    "H4": 325,
    "H5": 50,
    "H6": 30,
}


class FakeSMBusHandle:
    def __init__(self, chip: "FakeBME280Chip", bus_id: int) -> None:
        self.chip = chip
        self.bus_id = bus_id
        self.closed = False

    def _check(self) -> None:
        if self.closed:
            raise OSError("I/O operation on closed bus")
        if self.chip.fail_ops_remaining > 0:
            self.chip.fail_ops_remaining -= 1
            raise OSError(5, "injected I2C I/O error")

    def close(self) -> None:
        self.closed = True

    def write_byte_data(self, address: int, register: int, value: int) -> None:
        self._check()
        self.chip.writes.append((address, register, value))
        self.chip.memory[register] = value

    def read_byte_data(self, address: int, register: int) -> int:
        self._check()
        if register == 0xF3:  # STATUS
            if self.chip.stuck_busy:
                return 0x08
            if self.chip.busy_polls_remaining > 0:
                self.chip.busy_polls_remaining -= 1
                return 0x08
            return 0x00
        return self.chip.memory[register] if 0 <= register < len(self.chip.memory) else 0

    def read_i2c_block_data(self, address: int, register: int, length: int) -> list[int]:
        self._check()
        return list(self.chip.memory[register : register + length])


class FakeBME280Chip:
    def __init__(
        self,
        *,
        chip_id: int = 0x60,
        calib: dict[str, int] | None = None,
        adc_t: int = 519888,
        adc_p: int = 415148,
        adc_h: int = 30000,
    ) -> None:
        self.chip_id = chip_id
        self.calib = dict(DEFAULT_CALIB, **(calib or {}))
        self.adc_t = adc_t
        self.adc_p = adc_p
        self.adc_h = adc_h
        self.busy_polls_remaining = 0
        self.stuck_busy = False
        self.fail_ops_remaining = 0
        self.writes: list[tuple[int, int, int]] = []
        self.handles: list[FakeSMBusHandle] = []
        self.memory = self._build_memory()
        self._sync_data_registers()

    def _build_memory(self) -> bytearray:
        mem = bytearray(256)
        c = self.calib
        mem[0xD0] = self.chip_id
        struct.pack_into("<Hhh", mem, 0x88, c["T1"], c["T2"], c["T3"])
        struct.pack_into("<H", mem, 0x8E, c["P1"])
        struct.pack_into(
            "<8h",
            mem,
            0x90,
            c["P2"],
            c["P3"],
            c["P4"],
            c["P5"],
            c["P6"],
            c["P7"],
            c["P8"],
            c["P9"],
        )
        mem[0xA0] = 0x00  # reserved byte between P9 and H1
        mem[0xA1] = c["H1"]
        struct.pack_into("<h", mem, 0xE1, c["H2"])
        mem[0xE3] = c["H3"]
        mem[0xE4] = (c["H4"] >> 4) & 0xFF
        mem[0xE5] = ((c["H5"] & 0x0F) << 4) | (c["H4"] & 0x0F)
        mem[0xE6] = (c["H5"] >> 4) & 0xFF
        struct.pack_into("<b", mem, 0xE7, c["H6"])
        return mem

    def _sync_data_registers(self) -> None:
        m = self.memory
        m[0xF7] = (self.adc_p >> 12) & 0xFF
        m[0xF8] = (self.adc_p >> 4) & 0xFF
        m[0xF9] = (self.adc_p & 0x0F) << 4
        m[0xFA] = (self.adc_t >> 12) & 0xFF
        m[0xFB] = (self.adc_t >> 4) & 0xFF
        m[0xFC] = (self.adc_t & 0x0F) << 4
        m[0xFD] = (self.adc_h >> 8) & 0xFF
        m[0xFE] = self.adc_h & 0xFF

    def set_adc(self, *, adc_t: int | None = None, adc_p: int | None = None, adc_h: int | None = None) -> None:
        if adc_t is not None:
            self.adc_t = adc_t
        if adc_p is not None:
            self.adc_p = adc_p
        if adc_h is not None:
            self.adc_h = adc_h
        self._sync_data_registers()

    def bus_factory(self, bus_id: int) -> FakeSMBusHandle:
        handle = FakeSMBusHandle(self, bus_id)
        self.handles.append(handle)
        return handle


class StubSensor:
    """Simple sensor stand-in for logger and HTTP tests."""

    def __init__(
        self,
        sensor_id: str,
        *,
        driver: str = "stub",
        values: dict[str, float] | None = None,
        error: Exception | None = None,
        log_enabled: bool = True,
    ) -> None:
        self.id = sensor_id
        self.driver = driver
        self.values = values or {"temperature_c": 25.0}
        self.error = error
        self.log_enabled = log_enabled
        self.read_count = 0
        self.closed = False

    def read(self) -> dict[str, Any]:
        self.read_count += 1
        if self.error is not None:
            raise self.error
        return {
            "sensor": self.id,
            "driver": self.driver,
            "timestamp": "2026-12-26T18:30:00+08:00",
            "values": dict(self.values),
        }

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "driver": self.driver,
            "log_enabled": self.log_enabled,
            "available": self.error is None,
            "last_error": str(self.error) if self.error else None,
        }

    def close(self) -> None:
        self.closed = True
