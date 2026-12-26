"""In-memory fake of spidev.SpiDev simulating a BME280 chip over SPI.

Protocol rules modeled after the Bosch BME280 datasheet:
- Bit 7 of the first (command) byte is 1 for read and 0 for write.
- A read transaction sends 1 command byte plus N clock-out bytes with CS held low;
  byte 0 received during the command byte is ignored and data starts at byte 1.
- A write transaction sends [reg & 0x7F, value] with CS held low.
- On power-up the chip is on I2C; the first SPI transaction latches SPI mode.
"""

from __future__ import annotations

from typing import Any

from tests.fake_smbus import FakeBME280Chip

BME280_REG_CHIP_ID = 0xD0
BME280_REG_STATUS = 0xF3


class FakeSpiDevHandle:
    """One opened spidev handle. Each xfer2() call is one CS-low transaction."""

    def __init__(
        self, chip: "FakeBME280SpiChip", bus_id: int, chip_select: int
    ) -> None:
        self.chip = chip
        self.bus_id = bus_id
        self.chip_select = chip_select
        self.closed = False
        self.settings_log: list[tuple[str, Any]] = []
        self.transfers: list[list[int]] = []
        self._mode = 0
        self._max_speed_hz = 500_000
        self._bits_per_word = 8

    def _check(self) -> None:
        if self.closed:
            raise OSError("I/O operation on closed SPI device")
        if self.chip.fail_ops_remaining > 0:
            self.chip.fail_ops_remaining -= 1
            raise OSError(5, "injected SPI I/O error")

    @property
    def mode(self) -> int:
        return self._mode

    @mode.setter
    def mode(self, value: int) -> None:
        self._check()
        if value not in (0, 1, 2, 3):
            raise TypeError("mode must be an integer between 0 and 3")
        self._mode = value
        self.settings_log.append(("mode", value))

    @property
    def max_speed_hz(self) -> int:
        return self._max_speed_hz

    @max_speed_hz.setter
    def max_speed_hz(self, value: int) -> None:
        self._check()
        self._max_speed_hz = value
        self.settings_log.append(("max_speed_hz", value))

    @property
    def bits_per_word(self) -> int:
        return self._bits_per_word

    @bits_per_word.setter
    def bits_per_word(self, value: int) -> None:
        self._check()
        self._bits_per_word = value
        self.settings_log.append(("bits_per_word", value))

    def close(self) -> None:
        self.closed = True

    def xfer2(self, values: list[int]) -> list[int]:
        tx = list(values)
        self._check()
        if not tx:
            raise ValueError("Empty argument list.")
        if self._bits_per_word != 8:
            raise ValueError("BME280 SPI requires 8 bits per word")
        self.transfers.append(tx)
        self.chip.transactions.append(tx)

        # The first SPI transaction after power-up switches from I2C to SPI;
        # optionally model that its read data is not yet valid.
        if not self.chip.spi_interface_selected:
            self.chip.spi_interface_selected = True
            if self.chip.invalid_first_transaction:
                return [0x00] * len(tx)

        cmd = tx[0]
        if cmd & 0x80:
            # Read: command byte has RW=1 (BME280 registers all have bit 7 set).
            reg = cmd
            length = len(tx) - 1
            if reg == BME280_REG_STATUS:
                status = self.chip.read_status()
                data = [status] + self._mem_slice(reg + 1, length - 1)
            else:
                data = self._mem_slice(reg, length)
            # Byte 0 corresponds to the command byte on MISO; data follows.
            return [0x00] + data

        # Write: command byte has RW=0, so register address has bit 7 restored.
        reg = cmd | 0x80
        if len(tx) < 2:
            raise ValueError("SPI write requires a value byte")
        value = tx[1]
        self.chip.register_writes.append((reg, value))
        self.chip.memory[reg] = value
        return [0x00] * len(tx)

    def _mem_slice(self, start: int, length: int) -> list[int]:
        if length <= 0:
            return []
        end = start + length
        chunk = list(self.chip.memory[start:end])
        if len(chunk) < length:
            chunk.extend([0] * (length - len(chunk)))
        return chunk


class FakeBME280SpiChip(FakeBME280Chip):
    """SPI counterpart to FakeBME280Chip sharing calibration/ADC memory setup."""

    def __init__(
        self,
        *,
        chip_id: int = 0x60,
        calib: dict[str, int] | None = None,
        adc_t: int = 519888,
        adc_p: int = 415148,
        adc_h: int = 30000,
        invalid_first_transaction: bool = False,
    ) -> None:
        super().__init__(
            chip_id=chip_id, calib=calib, adc_t=adc_t, adc_p=adc_p, adc_h=adc_h
        )
        self.invalid_first_transaction = invalid_first_transaction
        self.spi_interface_selected = False
        self.register_writes: list[tuple[int, int]] = []
        self.transactions: list[list[int]] = []
        self.handles: list[FakeSpiDevHandle] = []

    def read_status(self) -> int:
        if self.stuck_busy:
            return 0x08
        if self.busy_polls_remaining > 0:
            self.busy_polls_remaining -= 1
            return 0x08
        return 0x00

    def spi_factory(self, bus_id: int, chip_select: int) -> FakeSpiDevHandle:
        handle = FakeSpiDevHandle(self, bus_id, chip_select)
        self.handles.append(handle)
        return handle
