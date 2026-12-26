# Hardware, Wiring, and OS Preparation

[Back to README](../../README-en.md) · Language: [中文](../hardware.md) / English

Related: [Configuration](configuration.md) · [Deployment and troubleshooting](deployment.md)

---

## Driver behavior

The detailed characteristics below apply to the built-in BME280 and DHT11 drivers; wiring and OS dependencies follow.

### BME280 driver (I2C / SPI)

performs an on-demand measurement in forced mode, checks chip ID `0x60`, and applies Bosch's floating-point compensation formulas with 2x temperature, 16x pressure, and 1x humidity oversampling and IIR filter coefficient 16. SPI supports mode 0 and mode 3 up to 10 MHz; on open it performs one `CHIP_ID` dummy read first to switch a freshly powered BME280 from its default I2C interface to SPI, then reads and verifies the chip ID. On I/O, runtime, or timeout errors it closes the bus handle, reopens it, and retries once before raising `SensorError`. Access is protected by locks for multi-threaded HTTP requests.

### DHT11 driver (GPIO)

18 ms start-low signal followed by decoding from kernel GPIO edge timestamps (not userspace per-bit polling). Auto-detects `python3-libgpiod` 1.6.x (Bookworm default, releasing and immediately re-requesting edge monitoring with back-to-back C calls after driving low) and 2.x (`LineSettings` + `reconfigure_lines` in-place reconfiguration without releasing the line). Syncs on the ~80 us response high pulse (tolerating a missed first response-low falling edge), validates bit timing, checksum, and value ranges, and supports decimal-bearing DHT11 variants and negative temperature encoding. Every `read()` performs a fresh measurement, enforces a minimum ~1.1 s interval between start signals, closes and reopens handles on failure with up to 4 attempts, and raises `SensorError` when attempts are exhausted.

## Wiring (3.3 V logic)

BME280 I2C and SPI use different pin functions on the chip; do not wire the same BME280 to both at once. Make sure signal levels are 3.3 V.

### I2C wiring

| BME280 pin | Raspberry Pi physical pin | Notes |
|---|---|---|
| VCC / VIN | Pin 1 (3.3V) | If using a 5 V-tolerant breakout board with its own regulator, you may also connect Pin 2 (5V) according to that board's specifications |
| GND | Pin 6 (GND) | Ground |
| SDA (SDI) | Pin 3 (GPIO2 / SDA1) | I2C data |
| SCL (SCK) | Pin 5 (GPIO3 / SCL1) | I2C clock |
| SDO | Open/high for `0x77`, GND for `0x76` | Selects the I2C slave address on most modules; check your breakout board's labeling |
| CSB | Tie to VDDIO / 3.3V (often pulled up on the breakout) | Datasheet requires CSB high to select I2C |

### SPI wiring (4-wire SPI, SPI0 shown as example)

| BME280 pin | Raspberry Pi physical pin | Notes |
|---|---|---|
| VCC / VIN | Pin 1 (3.3V) | 3.3V supply |
| GND | Pin 6 (GND) | Ground |
| SDI / SDA | Pin 19 (GPIO10 / SPI0_MOSI) | SPI host MOSI to sensor data input |
| SDO | Pin 21 (GPIO9 / SPI0_MISO) | Sensor data output to host MISO; in SPI mode this is not the I2C address strap |
| SCK / SCL | Pin 23 (GPIO11 / SPI0_SCLK) | SPI clock |
| CSB | Pin 24 (GPIO8 / SPI0_CE0) or Pin 26 (GPIO7 / SPI0_CE1) | Active-low chip select, must be wired; CE0 corresponds to `chip_select: 0`, CE1 to `chip_select: 1` |

> **Note:** Many inexpensive BME280 breakouts only break out 4 I2C pins (VCC, GND, SCL, SDA), or tie CSB high on the PCB without exposing CSB/SDO; those boards cannot be used over SPI. Use a breakout that explicitly supports SPI and exposes CSB and SDO, and follow its silkscreen/schematic for pin names.

### DHT11 wiring (GPIO single-bus, 3.3 V)

Example with a common 3-pin DHT11 module on BCM GPIO4:

| DHT11 module pin | Raspberry Pi physical pin | Notes |
|---|---|---|
| VCC (`+` / 3V3) | Pin 1 (3.3V) | Powering from 3.3 V avoids 5 V pull-ups on the data line |
| DATA (`OUT` / `S` / `SIG`) | Pin 7 (BCM GPIO4) | Config `pin` is the BCM number `4`, not physical pin `7` (or `4`) |
| GND (`-`) | Pin 6 (GND) | Ground |

Wiring notes:

- **`pin` is the BCM GPIO number** (the line offset on the gpiochip), e.g. GPIO4 is physical Pin 7 with BCM number `4`. Check the header pinout with `pinout` or an official pinout diagram.
- **Pull-up resistor:** the DHT11 bus idles high and needs a pull-up to 3.3 V. Three-pin modules usually include a 4.7 kΩ or 10 kΩ pull-up on the PCB; bare 4-pin DHT11 packages (with one NC pin) generally **require an external** 4.7 kΩ–10 kΩ pull-up to 3.3 V. External pull-up also keeps the bus cleanly high during the brief release/re-request window on the libgpiod 1.6.x backend.
- **Never pull DATA up to 5 V straight into a Pi GPIO** (Pi GPIOs are not 5 V tolerant). Use 3.3 V supply (DHT11 typically operates at 3.3 V–5.5 V) or a proper level divider/shifter.
- **Avoid reserved or busy pins:** if I2C is enabled, GPIO2/GPIO3 (Pin 3/Pin 5) are in use; likewise avoid pins used by SPI, UART, or other services. Do **not** enable the kernel `dtoverlay=dht11` overlay on the same pin — the kernel driver would claim the GPIO and cause `Device or resource busy` errors here.
- The driver tries internal pull-up bias (and falls back automatically if unsupported), but internal pull-ups are weak (tens of kΩ); keep wiring short and prefer an external 4.7 kΩ–10 kΩ pull-up.

## Enable buses and install dependencies

For I2C on Raspberry Pi OS, run:

```bash
sudo raspi-config          # Interface Options -> I2C -> Enable (then reboot if prompted)
sudo apt update
sudo apt install -y python3-smbus2 i2c-tools
i2cdetect -y 1             # Verify an address such as 76 or 77 appears on bus 1
```

Always check the real I2C bus and address on the target hardware rather than assuming `0x77`. If an address has no device attached, reads typically fail with `Errno 121 Remote I/O error`.

For SPI on Raspberry Pi OS, run:

```bash
sudo raspi-config          # Interface Options -> SPI -> Enable (then reboot if prompted)
sudo apt update
sudo apt install -y python3-spidev
ls -l /dev/spidev*         # Confirm device nodes such as /dev/spidev0.0 and /dev/spidev0.1 exist
```

SPI devices are not enumerated by `i2cdetect`; use `ls -l /dev/spidev*` to verify the device node exists, then start the service with the matching `bus` and `chip_select` and check readings (or enable `strict_startup` to fail fast).

DHT11 uses a GPIO single-wire bus: it does **not** need I2C/SPI enabled in `raspi-config`, nor `dtoverlay=dht11` or a reboot (this driver reads GPIO edges in userspace via `python3-libgpiod`):

```bash
sudo apt update
sudo apt install -y python3-libgpiod gpiod
ls -l /dev/gpiochip*             # Confirm GPIO character device nodes exist
gpiodetect                       # List gpiochips (optional, from the gpiod CLI package)
gpioinfo                         # Inspect line ownership to avoid busy pins
```

`python3-libgpiod` provides the Python module `gpiod`, whereas the `gpiod` apt package provides command-line tools such as `gpioinfo` and `gpiodetect` — don't confuse the two. Raspberry Pi OS Bookworm's default apt repo ships `python3-libgpiod` 1.6.3, while Trixie and `bookworm-backports` ship 2.x; this driver **auto-detects and supports both generations**, so Bookworm users do not need backports.

The gpiochip index for header GPIOs can differ by board model (for example Raspberry Pi 5 uses an RP1 controller). Use `gpiodetect` / `gpioinfo` to find which chip owns your GPIO line and set `gpio_chip` accordingly (default `0` -> `/dev/gpiochip0`).

Runtime code uses only the Python standard library; `smbus2` (I2C), `spidev` (SPI), and `gpiod` (GPIO) are imported lazily when a sensor of that kind first opens hardware. On Raspberry Pi OS, install them with apt as shown above. In pip-based environments, optional extras are available: `pip install '.[bme280]'` for `smbus2>=0.4`, `pip install '.[bme280-spi]'` for `spidev>=3.5`, and `pip install '.[dht11]'` for `gpiod>=1.6` (combine BME280 extras as `pip install '.[bme280,bme280-spi]'`). Installing `gpiod` via pip compiles a C extension and requires system `libgpiod-dev` and Python headers, so apt's `python3-libgpiod` is strongly preferred on Raspberry Pi OS.

## Permissions for non-root execution

By default the systemd unit runs as `root`. To run it as an unprivileged user, add that user to the group owning the relevant device nodes:

- I2C: `/dev/i2c-*` is normally `root:i2c` (`0660`) -> user needs group `i2c`.
- SPI: `/dev/spidev*` is normally `root:spi` (`0660`) -> user needs group `spi` (a different group from I2C's `i2c`).
- GPIO (DHT11): `/dev/gpiochip*` is normally `root:gpio` (`0660`) -> user needs group `gpio`.

```bash
sudo usermod -aG i2c <user>       # I2C only
sudo usermod -aG spi <user>       # SPI only
sudo usermod -aG gpio <user>      # GPIO only (DHT11)
# or combine interfaces as needed:
sudo usermod -aG i2c,spi,gpio <user>
```

Check actual ownership with `ls -l /dev/i2c-* /dev/spidev* /dev/gpiochip*`. The user must re-login (or the service must be restarted with the supplementary group configured in systemd) for group membership to apply. See [Deployment and troubleshooting](deployment.md#running-as-a-non-root-user) for the systemd settings.
