# Sensor Nexus

[中文](README.md) | English

A lightweight HTTP API service for sensors on Raspberry Pi and other Linux devices. It is built with the **Python standard-library HTTP server + `smbus2` (I2C) / `spidev` (SPI) / `python3-libgpiod` (GPIO)**, requires no web framework or virtual environment, requires Python 3.10 or newer, and runs directly with the system Python on Raspberry Pi OS. Apart from `smbus2` / `spidev` / `gpiod` (needed to talk to hardware), runtime code uses only the Python standard library (`dependencies = []` in `pyproject.toml`), and all three hardware libraries are imported lazily when a sensor of that kind is first opened.

Supported hardware includes the **Bosch BME280** (temperature, barometric pressure, and relative humidity, `driver: "bme280"`) and the **Aosong DHT11** (temperature and relative humidity, `driver: "dht11"`). BME280 supports **I2C or 4-wire SPI** selected per sensor with the `interface` field (`"i2c"` or `"spi"`, default `"i2c"`) and verifies chip ID `0x60`, so BMP280 and other devices are not accepted. DHT11 connects over a **GPIO single-wire bus** (`interface: "gpio"`, chosen automatically when `interface` is omitted) using the system `python3-libgpiod` package, auto-compatible with libgpiod 1.6.x and 2.x Python bindings, with no device-tree overlay changes or reboot required. The codebase is organized as a driver-plugin architecture so more sensors can be added later.

## Features

- **BME280 driver (I2C / SPI)**: performs an on-demand measurement in forced mode, checks chip ID `0x60`, and applies Bosch's floating-point compensation formulas with 2x temperature, 16x pressure, and 1x humidity oversampling and IIR filter coefficient 16. SPI supports mode 0 and mode 3 up to 10 MHz; on open it performs one `CHIP_ID` dummy read first to switch a freshly powered BME280 from its default I2C interface to SPI, then reads and verifies the chip ID. On I/O, runtime, or timeout errors it closes the bus handle, reopens it, and retries once before raising `SensorError`. Access is protected by locks for multi-threaded HTTP requests.
- **DHT11 driver (GPIO)**: 18 ms start-low signal followed by decoding from kernel GPIO edge timestamps (not userspace per-bit polling). Auto-detects `python3-libgpiod` 1.6.x (Bookworm default, releasing and immediately re-requesting edge monitoring with back-to-back C calls after driving low) and 2.x (`LineSettings` + `reconfigure_lines` in-place reconfiguration without releasing the line). Syncs on the ~80 us response high pulse (tolerating a missed first response-low falling edge), validates bit timing, checksum, and value ranges, and supports decimal-bearing DHT11 variants and negative temperature encoding. Every `read()` performs a fresh measurement, enforces a minimum ~1.1 s interval between start signals, closes and reopens handles on failure with up to 4 attempts, and raises `SensorError` when attempts are exhausted.
- **Calibration and environmental conversions**: temperature, pressure, and humidity offsets; Magnus-formula relative-humidity compensation for temperature offsets (water-vapor partial pressure held constant); and sea-level pressure (QNH) calculation from site altitude using the ISA formula. `Calibration.apply()` processes only the metrics present in the reading: DHT11 supports temperature/humidity offsets and humidity temperature compensation, but not pressure offset or altitude conversion (non-zero `pressure_offset` and non-null `altitude_m` are rejected at config time).
- **Multiple sensor instances**: mix multiple BME280 (different I2C buses/addresses or SPI buses/chip-selects) and DHT11 (different GPIO pins or gpiochips) in one config across I2C, SPI, and GPIO, each with its own `id`, calibration parameters, and `log_enabled` flag.
- **Web monitoring dashboard**: built-in browser UI at the root path `/` with prominent current readings and deltas, live trend curves (5-second updates by default, adjustable interval and window, pausable), and historical curves read from the JSONL log (preset ranges, custom start/end times, shape-preserving downsampling). Switchable Chinese/English language and light/dark theme (remembered locally). Pure vanilla HTML/CSS/Canvas with zero external scripts, fonts, or styles — works on an offline LAN.
- **Unified JSON REST API**: versioned `/api/v1/...` routes served over HTTP/1.1 with `Content-Length` and `Content-Type: application/json; charset=utf-8`, plus CORS (`Access-Control-Allow-Origin: *`) and `Cache-Control: no-store` by default. Besides `/` (and `/style.css`, `/app.js`) serving the dashboard, other unmatched GET paths still return 404, and `POST`/`PUT`/`DELETE`/`PATCH` return 405.
- **Periodic JSONL data logging**: a background thread appends readings as JSON Lines (JSONL) at a fixed interval and records an initial batch immediately on start. One sensor's read failure is reported to stderr (journald under systemd) and does not block other sensors from being written.
- **Flexible execution and calibration import**: run directly from a source checkout without installing, or deploy with the provided systemd unit template and installation script. Flat calibration JSON files can be imported through `--config` or `--calibration-file`.

## Project layout

```text
sensor-nexus/
├── sensor_nexus/               # Python package (can be run directly with python3 -m sensor_nexus)
│   ├── cli.py                  # CLI arguments, startup checks, signal handling, graceful shutdown
│   ├── config.py               # JSON config loading, CLI merging, validation, flat calibration import
│   ├── calibration.py          # Offsets, Magnus humidity compensation, ISA sea-level pressure
│   ├── http_server.py          # ThreadingHTTPServer, REST handler, Web UI and history routes
│   ├── datalogger.py           # Background periodic JSONL writer
│   ├── history.py              # Backward chunked JSONL reader with LTTB downsampling
│   ├── web/                    # Offline static Web dashboard (index.html, style.css, app.js)
│   └── sensors/
│       ├── base.py             # Sensor ABC, SensorError, unified reading/status envelopes
│       ├── bme280.py           # BME280 I2C/SPI driver and compensation math
│       ├── dht11.py            # DHT11 GPIO driver (python3-libgpiod v1/v2 adapters and decoder)
│       └── __init__.py         # Driver registry DRIVERS and create_sensor factory
├── deploy/
│   ├── sensor-nexus.service    # systemd unit template
│   └── install.sh              # Installer to run on the target Raspberry Pi
├── tests/                      # Standard-library unittest suite with fake SMBus, SpiDev, and gpiod v1/v2
├── config.example.json         # Example JSON configuration
└── pyproject.toml              # Package metadata; requires Python >= 3.10
```

## Hardware and OS preparation (Raspberry Pi)

### 1. Wiring (3.3 V logic)

BME280 I2C and SPI use different pin functions on the chip; do not wire the same BME280 to both at once. Make sure signal levels are 3.3 V.

#### I2C wiring

| BME280 pin | Raspberry Pi physical pin | Notes |
|---|---|---|
| VCC / VIN | Pin 1 (3.3V) | If using a 5 V-tolerant breakout board with its own regulator, you may also connect Pin 2 (5V) according to that board's specifications |
| GND | Pin 6 (GND) | Ground |
| SDA (SDI) | Pin 3 (GPIO2 / SDA1) | I2C data |
| SCL (SCK) | Pin 5 (GPIO3 / SCL1) | I2C clock |
| SDO | Open/high for `0x77`, GND for `0x76` | Selects the I2C slave address on most modules; check your breakout board's labeling |
| CSB | Tie to VDDIO / 3.3V (often pulled up on the breakout) | Datasheet requires CSB high to select I2C |

#### SPI wiring (4-wire SPI, SPI0 shown as example)

| BME280 pin | Raspberry Pi physical pin | Notes |
|---|---|---|
| VCC / VIN | Pin 1 (3.3V) | 3.3V supply |
| GND | Pin 6 (GND) | Ground |
| SDI / SDA | Pin 19 (GPIO10 / SPI0_MOSI) | SPI host MOSI to sensor data input |
| SDO | Pin 21 (GPIO9 / SPI0_MISO) | Sensor data output to host MISO; in SPI mode this is not the I2C address strap |
| SCK / SCL | Pin 23 (GPIO11 / SPI0_SCLK) | SPI clock |
| CSB | Pin 24 (GPIO8 / SPI0_CE0) or Pin 26 (GPIO7 / SPI0_CE1) | Active-low chip select, must be wired; CE0 corresponds to `chip_select: 0`, CE1 to `chip_select: 1` |

> **Note:** Many inexpensive BME280 breakouts only break out 4 I2C pins (VCC, GND, SCL, SDA), or tie CSB high on the PCB without exposing CSB/SDO; those boards cannot be used over SPI. Use a breakout that explicitly supports SPI and exposes CSB and SDO, and follow its silkscreen/schematic for pin names.

#### DHT11 wiring (GPIO single-bus, 3.3 V)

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

### 2. Enable buses and install dependencies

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

### 3. Permissions for non-root execution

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

Check actual ownership with `ls -l /dev/i2c-* /dev/spidev* /dev/gpiochip*`. The user must re-login (or the service must be restarted with the supplementary group configured in systemd) for group membership to apply. See the later section “Running as a non-root user” for the systemd settings.

## Quick start

Run these commands from the repository root. No installation step is needed for development or manual runs — start with `python3 -m sensor_nexus` (Python 3.10 or newer required), but the matching hardware library (`smbus2` for BME280 I2C, `spidev` for BME280 SPI, `python3-libgpiod` for DHT11 GPIO) must be installed to communicate with real hardware.

### 1. Run with defaults

```bash
python3 -m sensor_nexus
```

Defaults: HTTP `0.0.0.0:8000`, one BME280 with `id` `bme280` on I2C bus `1` at address `0x77`, `strict_startup` disabled, and file logging disabled.

Open the Web dashboard in a browser at the root URL `http://<device-address>:8000/` (or `http://127.0.0.1:8000/` locally). To see historical curves, set `logging.file` in the config or pass `--log-file`.

Check it from another terminal:

```bash
curl -s http://127.0.0.1:8000/api/v1/health
curl -s http://127.0.0.1:8000/api/v1/sensors/bme280
```

### 2. Override parameters from the CLI or import a flat calibration file

All numeric calibration and altitude values below are synthetic examples:

```bash
python3 -m sensor_nexus \
  --host 0.0.0.0 --port 8000 \
  --bus 1 --address 0x76 \
  --temp-offset 0.5 --pressure-offset -1.0 --humidity-offset 2.0 \
  --altitude 100.0 \
  --log-file /tmp/sensor-nexus-data.jsonl --log-interval 60
```

To run the implicit default sensor over SPI (for example SPI0 CE0, i.e. `/dev/spidev0.0`):

```bash
python3 -m sensor_nexus \
  --interface spi --bus 0 --chip-select 0 \
  --host 0.0.0.0 --port 8000
```

To run an implicit default DHT11 over GPIO (for example BCM GPIO4, physical Pin 7):

```bash
python3 -m sensor_nexus \
  --driver dht11 --pin 4 --gpio-chip 0 \
  --host 0.0.0.0 --port 8000 --strict-startup
```

Here the implicit sensor has `id: "dht11"`, `driver: "dht11"`, and `interface: "gpio"` (`--interface gpio` is also accepted explicitly); `pin` is required and `gpio_chip` defaults to `0`. Without `--driver`, defaults remain the original BME280 settings.

To import a flat calibration JSON file instead of individual offset flags:

```bash
python3 -m sensor_nexus --calibration-file /tmp/calibration.json
```

The flat calibration file may contain `enabled`, `temp_offset`, `pressure_offset`, `humidity_offset`, `rh_temp_compensation`, and `altitude_m`. If it also contains `log_file` or `log_interval_seconds`, the former takes effect when no non-null path is supplied via `--log-file` or config-file `logging.file`, and the latter takes effect when `--log-interval` is not given and the config file does not set `logging.interval_seconds`.

The program **never** loads a calibration file implicitly. Calibration JSON files must be supplied explicitly through `--config` or `--calibration-file`, or set via calibration CLI flags.

### 3. Run with a JSON configuration file

```bash
cp config.example.json config.json
# Edit config.json (ignored by .gitignore), then:
python3 -m sensor_nexus --config config.json
```

A JSON configuration file is recommended for multi-sensor setups or systemd deployments.

## Configuration

A complete single-sensor configuration from `config.example.json` is shown below:

```json
{
  "server": {
    "host": "0.0.0.0",
    "port": 8000,
    "strict_startup": false
  },
  "logging": {
    "file": null,
    "interval_seconds": 300
  },
  "sensors": [
    {
      "id": "bme280",
      "driver": "bme280",
      "bus": 1,
      "address": "0x77",
      "log_enabled": true,
      "calibration": {
        "enabled": true,
        "temp_offset": 0.0,
        "pressure_offset": 0.0,
        "humidity_offset": 0.0,
        "rh_temp_compensation": true,
        "altitude_m": null
      }
    }
  ]
}
```

Unknown keys inside `server`, `logging`, each `sensors[i]` entry, each `calibration` object, and flat calibration files are rejected with an `Error: invalid configuration: ...` message. Boolean fields (`strict_startup`, `log_enabled`, `enabled`, `rh_temp_compensation`) must be JSON booleans (`true` or `false`), not `0` or `1`.

### `server` fields

| Field | Type / default | Description |
|---|---|---|
| `host` | string, `"0.0.0.0"` | HTTP bind address; must be a non-empty string |
| `port` | integer, `8000` | HTTP port in `0`–`65535`; `0` binds an ephemeral port (mainly useful for tests) |
| `strict_startup` | boolean, `false` | If `true`, a failed startup sensor read aborts startup with exit code 1; if `false`, HTTP starts anyway and sensor reads are retried on demand |

#### What `strict_startup` does and does not control

- With `strict_startup: true`, after constructing sensor objects the process checks them sequentially with `read()`, stopping at the first failure. If any sensor fails, all created sensors are closed, `Error: sensor startup check failed: ...` is written, and the process exits with status `1` before serving HTTP.
- With `strict_startup: false` (the default), the same startup warm-up `read()` is still attempted for each sensor so initial status is populated. Failures only print a `Warning: sensor '<id>' not readable at startup: ...` line to stderr. The HTTP server still starts, and subsequent requests attempt fresh reads.
- Runtime retry behavior is independent of `strict_startup`: the BME280 driver closes and reopens the bus and retries once on read errors, and endpoints return `503` while a sensor remains unreadable. Once the hardware recovers, subsequent requests succeed without restarting the service.
- `strict_startup` only controls startup sensor read checks. It does **not** make configuration errors, HTTP port bind failures, or data-logger file open/permission errors non-fatal; those always abort startup.

Under systemd with `Restart=always` and `RestartSec=5` (the defaults in this repository), `strict_startup: true` plus an unreadable sensor causes the service to exit and be restarted every 5 seconds until the sensor becomes readable. With `strict_startup: false`, the HTTP API stays up and exposes health/status endpoints while sensor-reading endpoints report failures.

### `logging` fields

| Field | Type / default | Description |
|---|---|---|
| `file` | string or `null`, `null` | Path of the JSONL file to append to; `null` disables file logging (and makes Web historical curves unavailable). `~` is expanded and relative paths are resolved against the process working directory; absolute paths are recommended for services |
| `interval_seconds` | number, `300` | Seconds between background log records; must be greater than `0` |

Logging startup behavior:

- If `logging.file` is set, its parent directory is created with `os.makedirs(..., exist_ok=True)`, and the file is opened in append mode **before** `serve_forever()` starts.
- Opening the file requires write permission on the file (if it already exists) or on its parent directory (if it must be created). Running as a non-root user and pointing `logging.file` directly into a root-owned directory such as `/var/log` will fail with `Permission denied`.
- If the data logger cannot start, the process closes the HTTP server socket and sensors and exits with `Error: cannot start data logger: ...` (exit code 1), regardless of `strict_startup`.

### `sensors` array elements

`sensors`, when present, must be a non-empty array with unique `id` values. Each element supports:

| Field | Type / default | Description |
|---|---|---|
| `id` | string, required | Instance identifier matching `^[A-Za-z0-9_-]+$`; used in URLs and JSON output |
| `driver` | string, `"bme280"` | Driver name; must be registered in `sensor_nexus.sensors.DRIVERS` (`"bme280"` or `"dht11"`) |
| `interface` | string; defaults to `"i2c"` for `bme280`, `"gpio"` for `dht11` | Interface: `"i2c"`, `"spi"`, or `"gpio"`. `bme280` allows only `"i2c"`/`"spi"` and `dht11` allows only `"gpio"`; mismatches raise `ValueError` |
| `bus` | integer, `1` for I2C, `0` for SPI | Bus number `>= 0`: maps to `/dev/i2c-<bus>` for I2C and the bus part of `/dev/spidev<bus>.<chip_select>` for SPI. Defaults to `1` (I2C) or `0` (SPI) when omitted. **Not used for `gpio`**: setting `bus` explicitly with `interface: "gpio"` is rejected |
| `address` | string or integer, `"0x77"` | I2C slave address in range `0x03`–`0x77` as a hex string (`"0x76"`), decimal integer (`118`), or decimal string (`"118"`); booleans are rejected. **I2C only**: specifying `address` explicitly with `interface: "spi"` or `"gpio"` is rejected |
| `chip_select` | integer, `0` for SPI | SPI chip-select (device) number in range `0`–`255` — the `<chip_select>` in `/dev/spidev<bus>.<chip_select>` (CE0 -> `0`, CE1 -> `1`). **Only settable with `interface: "spi"`** |
| `max_speed_hz` | integer, `1000000` | SPI clock in Hz, range `1`–`10000000` (BME280 maximum SPI clock is 10 MHz). **Only settable with `interface: "spi"`** |
| `spi_mode` | integer, `0` | SPI mode: `0` (CPOL=0, CPHA=0) or `3` (CPOL=1, CPHA=1); BME280 does not support modes 1/2. **Only settable with `interface: "spi"`** |
| `pin` | integer, required for GPIO | BCM GPIO number (gpiochip line offset) in range `0`–`1023`, strictly an integer (booleans rejected). **Only allowed — and required — with `interface: "gpio"` (DHT11)**; setting it on I2C/SPI raises `ValueError` |
| `gpio_chip` | integer, `0` | GPIO chip index (`0` -> `/dev/gpiochip0`, `1` -> `/dev/gpiochip1`) in range `0`–`1023`, strictly an integer (booleans rejected). **Only settable with `interface: "gpio"`** |
| `log_enabled` | boolean, `true` | Whether this sensor is included in periodic writes to `logging.file`; HTTP endpoints still expose it when `false` |
| `calibration` | object, defaults below | Per-instance calibration parameters (DHT11 only accepts default pressure calibration values; see below) |
| `options` | object, `{}` | Optional free-form dictionary for driver extensions; must be a JSON object. Built-in `bme280` and `dht11` drivers currently ignore it (bus/GPIO settings use the dedicated fields above) |

Additional rules:

- `chip_select`, `max_speed_hz`, and `spi_mode` must be integers (booleans rejected) and are only accepted when `interface: "spi"`; providing any of them with `interface: "i2c"` or `"gpio"` raises `ValueError`. Conversely, `address` is rejected whenever `interface` is not `"i2c"` (`spi` and `gpio`).
- `pin` and `gpio_chip` are only allowed when `interface: "gpio"`, and `bus` is rejected for `gpio`. Internally, GPIO `SensorConfig` objects normalize `bus` and `address` to `None`.
- In `GET /api/v1/sensors`, I2C sensors report `"interface": "i2c"`, `"bus"`, and `"address"` as a lowercase two-digit hex string such as `"0x76"` (even if configured as a decimal integer). SPI sensors report `"interface": "spi"`, `"bus"`, `"chip_select"`, `"max_speed_hz"`, and `"spi_mode"`, without `"address"`. GPIO sensors report `"interface": "gpio"`, `"gpio_chip"`, and `"pin"`, without `"bus"` or `"address"`.

Single-sensor `interface: "spi"` configuration example (on SPI0 CE0, `/dev/spidev0.0`):

```json
{
  "id": "bme280_spi",
  "driver": "bme280",
  "interface": "spi",
  "bus": 0,
  "chip_select": 0,
  "max_speed_hz": 1000000,
  "spi_mode": 0,
  "log_enabled": true,
  "calibration": {
    "enabled": true,
    "altitude_m": 100.0
  }
}
```

You can also mix I2C and SPI BME280s in one `sensors` array (for example one on I2C address `0x77` and one on SPI0 CE1):

```json
{
  "sensors": [
    {
      "id": "indoor_i2c",
      "driver": "bme280",
      "interface": "i2c",
      "bus": 1,
      "address": "0x77"
    },
    {
      "id": "outdoor_spi",
      "driver": "bme280",
      "interface": "spi",
      "bus": 0,
      "chip_select": 1,
      "spi_mode": 0,
      "max_speed_hz": 1000000
    }
  ]
}
```

Single-sensor DHT11 example (BCM GPIO4; `interface` omitted defaults to `"gpio"`):

```json
{
  "sensors": [
    {
      "id": "living_dht11",
      "driver": "dht11",
      "pin": 4,
      "gpio_chip": 0,
      "log_enabled": true,
      "calibration": {
        "enabled": true,
        "temp_offset": 0.0,
        "humidity_offset": 0.0,
        "rh_temp_compensation": true
      }
    }
  ]
}
```

You can also mix BME280 and DHT11 in one `sensors` array:

```json
{
  "sensors": [
    {
      "id": "indoor_bme280",
      "driver": "bme280",
      "interface": "i2c",
      "bus": 1,
      "address": "0x77"
    },
    {
      "id": "bedroom_dht11",
      "driver": "dht11",
      "pin": 17
    }
  ]
}
```

> **Note:** `config.example.json` in this repository intentionally keeps only one I2C BME280 so fresh installs without a DHT11 do not poll a default GPIO. Add DHT11 entries to `sensors` as shown above when wiring one.

### `calibration` fields

| Field | Type / default | Description |
|---|---|---|
| `enabled` | boolean, `true` | Whether temperature, pressure, and humidity offsets and humidity temperature compensation are applied |
| `temp_offset` | number, `0.0` | Temperature offset in °C: `displayed_temperature = raw_temperature + temp_offset` |
| `pressure_offset` | number, `0.0` | Station-pressure offset in hPa: `displayed_pressure = raw_pressure + pressure_offset` |
| `humidity_offset` | number, `0.0` | Relative-humidity offset in %RH, added after temperature compensation; result is clamped to `0`–`100` |
| `rh_temp_compensation` | boolean, `true` | When `enabled` is `true` and `temp_offset != 0`, recompute RH with the Magnus saturation-vapor-pressure formula so water-vapor partial pressure is preserved |
| `altitude_m` | number or `null`, `null` | Site altitude in meters. When non-null, adds `pressure_sea_level_hpa` (QNH via the ISA formula) to `values` |

All returned `values` numbers are rounded to two decimal places. Humidity from raw chip compensation is also clamped to `0`–`100`.

> **Note on `enabled: false` and `altitude_m`:** `altitude_m` conversion is independent of `enabled`. Whenever `altitude_m` is non-null (and pressure is present), `pressure_sea_level_hpa` is emitted: with `enabled: true` it is computed from the station pressure after adding `pressure_offset`; with `enabled: false` no offsets are applied and it is computed from the raw station pressure.

**Calibration differences for DHT11:**

- DHT11 `values` contain only `temperature_c` and `humidity_percent` (never `pressure_hpa`), rounded to two decimal places like other sensors (native resolution is typically 1 °C / 1 %RH, with 0.1 steps on some newer variants).
- `temp_offset`, `humidity_offset`, `rh_temp_compensation`, and `enabled` all work normally: humidity temperature compensation runs first, then `humidity_offset`, then clamping to `0`–`100`.
- DHT11 has no pressure sensor, so `pressure_offset` must be its default `0.0` (non-zero raises `ValueError`) and `altitude_m` must be `null` (non-null raises `ValueError`). Keeping `pressure_offset: 0.0` and `altitude_m: null` in a shared template block is fine.

### Configuration precedence and merge rules

Overall precedence for corresponding settings is: **explicit CLI arguments > configuration file > built-in defaults**.

- **General overrides:** `--host`, `--port`, and `--log-interval` override their config-file counterparts when explicitly provided. `--log-file` overrides `logging.file` when explicitly given; when omitted, the config file's `logging.file` (including `null`) is kept, and `log_file` from a calibration file is used as a fallback only if there is still no logging path. `--strict-startup` can force `strict_startup` to `true`, but there is no CLI flag to force a config-file `strict_startup: true` back to `false`.
- **Implicit default sensor:** when the configuration has no `sensors` array (including no `--config`, a regular config without `sensors`, or a flat calibration document), a default BME280 sensor is created (`driver: "bme280"`, `id: "bme280"`, `interface: "i2c"`, `bus: 1`, `address: "0x77"`); passing `--driver dht11` creates an implicit DHT11 instead (`id` defaults to `"dht11"` and `interface` to `"gpio"`). The following single-sensor CLI options apply to it:
  - `--driver`, `--sensor-id`, `--bus`, `--address`, `--interface`, `--chip-select`, `--max-speed-hz`, `--spi-mode`, `--pin`, `--gpio-chip`
  - `--calibration-file` (imports a flat calibration JSON file)
  - `--temp-offset`, `--pressure-offset`, `--humidity-offset`, `--altitude`, `--no-rh-temp-comp`, `--no-calibration`
- **SPI constraints for the implicit sensor:** with `--interface spi`, `bus` defaults to `0`, `chip_select` defaults to `0`, `max_speed_hz` to `1000000`, and `spi_mode` to `0`. `--interface spi` and `--address` are mutually exclusive (`ValueError`); `--chip-select`, `--max-speed-hz`, and `--spi-mode` cannot be used for I2C or GPIO (only together with `--interface spi`). For the implicit default sensor `interface` is only set via the `--interface` CLI flag — a top-level `"interface"` key in a JSON config file is not mapped to the implicit sensor (use a `sensors` array to configure `interface` in JSON).
- **GPIO / DHT11 constraints for the implicit sensor:** with `--driver dht11`, `interface` defaults to `"gpio"`; `pin` is required (`--pin`) and `gpio_chip` defaults to `0` (`--gpio-chip`). `--interface gpio` is mutually exclusive with `--address`, `--bus`, `--chip-select`, `--max-speed-hz`, and `--spi-mode`. `--pin` and `--gpio-chip` only work with the `gpio` interface (so they cannot be combined with BME280). With `--driver dht11`, non-zero `--pressure-offset` and `--altitude` are also rejected, as are flat calibration files containing non-zero `pressure_offset` or non-null `altitude_m`.
- **Explicit `sensors` array conflicts:** if the configuration file contains `sensors`, passing `--driver`, `--sensor-id`, `--bus`, `--address`, `--interface`, `--chip-select`, `--max-speed-hz`, `--spi-mode`, `--pin`, `--gpio-chip`, `--temp-offset`, `--pressure-offset`, `--humidity-offset`, `--altitude`, `--no-rh-temp-comp`, or `--no-calibration` is rejected (`load_config` raises `ValueError`, and the CLI exits with an error) to avoid silently modifying multiple sensor instances. Put these settings in each sensor's JSON entry instead.
- **Special case for `--calibration-file`:** it imports a flat calibration file into the implicit default sensor and may contain calibration keys plus `log_file` / `log_interval_seconds`; any other keys are rejected. Combining it with a config file that defines `sensors` does **not** trigger the conflict above, but its calibration keys are not applied to the instances in `sensors` (configure `calibration` on each multi-sensor entry instead); only `log_file` / `log_interval_seconds` still act as logging fallbacks with the precedence described above. Also, combining a flat-calibration `--config` with `--calibration-file` is rejected.
- **No implicit calibration loading:** the program never reads calibration JSON from the home directory or any default location automatically; it must be specified explicitly via `--config`, `--calibration-file`, or calibration CLI flags.
- **Flat calibration JSON via `--config`:** a JSON document is treated as flat calibration when it has no `sensors` key and contains at least one calibration key or `log_file` / `log_interval_seconds`. Its calibration keys map to the default sensor and its `log_file` / `log_interval_seconds` map to logging configuration. Such a document cannot contain any other top-level keys (including `server` or `logging` sections); use a standard structure with `sensors` for multi-sensor or full configurations.

### CLI reference

Run `python3 -m sensor_nexus --help` for the canonical help output.

| Option | Meaning |
|---|---|
| `--config PATH` | Load JSON configuration from `PATH` |
| `--host HOST`, `--port PORT` | Override HTTP bind host and port (`0`–`65535`) |
| `--strict-startup` | Force startup sensor checks to be fatal on read failure |
| `--driver {bme280,dht11}` | Driver for the implicit default sensor (default `bme280`; with `dht11`, defaults `interface` to `gpio` and `id` to `dht11`; not for `sensors` configs) |
| `--sensor-id ID` | `id` for the implicit default sensor (defaults to `bme280` or `dht11`; not for `sensors` configs) |
| `--bus N` | I2C/SPI bus number for the implicit default sensor (default `1` for I2C, `0` for SPI; not for GPIO interface) |
| `--address ADDR` | I2C address for the implicit default sensor, hex (`0x76`) or decimal (`118`); cannot be combined with `--interface spi` or `--interface gpio` |
| `--interface {i2c,spi,gpio}` | Interface for the implicit default sensor (default `i2c`, or `gpio` when `--driver dht11`; not for `sensors` configs) |
| `--chip-select N` | SPI chip-select number for the implicit default sensor (default `0`, range `0`–`255`; requires `--interface spi`) |
| `--max-speed-hz HZ` | SPI clock in Hz for the implicit default sensor (default `1000000`, range `1`–`10000000`; requires `--interface spi`) |
| `--spi-mode MODE` | SPI mode for the implicit default sensor, `0` (default) or `3` (requires `--interface spi`) |
| `--pin N` | BCM GPIO number (line offset) for DHT11 (range `0`–`1023`; required with `--driver dht11`) |
| `--gpio-chip N` | gpiochip index for DHT11 (default `0` -> `/dev/gpiochip0`, range `0`–`1023`; GPIO interface only) |
| `--calibration-file PATH` | Import a flat calibration JSON file for the implicit default sensor |
| `--temp-offset X`, `--pressure-offset X`, `--humidity-offset X` | Override calibration offsets (implicit default sensor) |
| `--altitude METERS` | Set `altitude_m` (implicit default sensor) |
| `--no-rh-temp-comp` | Disable temperature-based RH compensation (implicit default sensor) |
| `--no-calibration` | Set `calibration.enabled` to `false` (implicit default sensor); `altitude_m` still applies if set |
| `--log-file PATH` | Append JSONL records to `PATH` (overrides `logging.file`) |
| `--log-interval SECONDS` | Override `logging.interval_seconds` (must be `> 0`) |
| `--version` | Print the package version and exit |

### Configuration troubleshooting examples

If systemd keeps restarting the service, inspect logs first:

```bash
journalctl -u sensor-nexus.service -n 100 --no-pager
systemctl status sensor-nexus.service --no-pager -l
```

Common startup errors and causes:

- `Error: invalid configuration: ...` — invalid JSON syntax, unknown section keys, duplicate/invalid sensor IDs, out-of-range port or address, non-boolean flags, mixing I2C/SPI/GPIO-specific parameters (such as `address` on SPI/GPIO, `bus` on `gpio`, missing `pin` on DHT11, `spi_mode: 1`, or non-zero `pressure_offset` / non-null `altitude_m` on DHT11), or conflicting single-sensor CLI overrides with a `sensors` array.
- `Error: cannot start data logger: [Errno 13] Permission denied: ...` — the configured `logging.file` cannot be opened for append by the service user. Fix directory/file ownership or point `logging.file` to a directory writable by that user; `strict_startup: false` does not bypass this check.
- `Error: cannot bind HTTP server on ...: [Errno 98] Address already in use` — another process (for example an earlier service instance or a different web service) is already listening on that port. The installer intentionally does not kill processes on the port.
- `Warning: sensor '...' not readable at startup: ...` — with `strict_startup: false`, startup continues. For I2C check `i2cdetect -y <bus>` and `address`; for SPI check `ls -l /dev/spidev*`, `bus`, `chip_select`, wiring (MOSI/MISO/SCK/CSB), and `spi_mode`. In both cases confirm the module is a BME280 (chip ID `0x60`). For DHT11 check `ls -l /dev/gpiochip*`, `gpiodetect`, and `gpioinfo` for device nodes, permissions, and line ownership, and verify the BCM `pin` number, DATA/GND/VCC wiring, external pull-up, and `gpio_chip`.
- `cannot open SPI device /dev/spidev... (check that SPI is enabled and user has access)` — SPI is not enabled in `raspi-config` (so `/dev/spidev*` is absent), the `bus`/`chip_select` device node does not exist, or the service user lacks permission (add it to the `spi` group).
- `smbus2 is not installed; ...`, `spidev is not installed; ...`, or `gpiod (python3-libgpiod) is not installed; ...` — the Python module for that hardware is missing from the system Python. Install with `sudo apt install python3-smbus2`, `sudo apt install python3-spidev`, or `sudo apt install python3-libgpiod` respectively; in non-strict mode HTTP still starts (reads return `503`) and retries on later requests.
- `unexpected chip ID ... on SPI bus ... chip select ...` — the SPI line returned an ID other than `0x60` (for example `0x58` is BMP280). Common causes: breakout ties CSB permanently high (no SPI support), swapped/wrong MOSI or MISO wiring, CSB not connected or wrong `chip_select`, mismatched SPI mode/speed, or a BMP280 module instead of BME280.
- DHT11 `Device or resource busy` (`Errno 16`) — the GPIO line is already claimed by another process or kernel driver. Inspect consumers with `gpioinfo`. A frequent cause is `dtoverlay=dht11,gpiopin=...` in `/boot/firmware/config.txt` (or `/boot/config.txt`) which attaches the kernel IIO driver to that pin. This driver does not need that overlay: remove the `dtoverlay=dht11` line, reboot, and also make sure no other script or service is using the same GPIO.
- DHT11 `timed out waiting for response edges`, `checksum mismatch`, `ambiguous bit high pulse`, or `GPIO edge buffer overflow` — the driver already retries internally with minimum-interval pacing (4 attempts by default) and only raises `SensorError` (HTTP `503`) after all attempts fail. Occasional single retries that recover on their own are usually GPIO IRQ latency jitter under load; persistent failures point to wiring or pull-up issues: check that DATA is on the configured BCM pin (not physical pin number), that a 4.7 kΩ–10 kΩ pull-up to 3.3 V is present, that DATA is not pulled up to 5 V, that leads are short and solidly connected, and that power is stable.

## HTTP API

All JSON endpoints return `application/json; charset=utf-8`; Web UI routes return HTML/CSS/JS. Every response carries these common headers:

- `Content-Length: ...` (enables HTTP/1.1 keep-alive connections)
- `Cache-Control: no-store`
- `Access-Control-Allow-Origin: *`
- `X-Content-Type-Options: nosniff`

The server uses HTTP/1.1 and `ThreadingHTTPServer`. The only API methods are `GET` and `OPTIONS`: query strings are ignored when routing (and parsed by endpoints that support them), and trailing slashes on known paths are tolerated.

| Method | Path | Description | Status codes |
|---|---|---|---|
| `GET` | `/api/v1/health` | Process liveness, version, and HTTP server uptime (does not guarantee sensors are readable) | `200` |
| `GET` | `/api/v1/sensors` | List configured sensors with hardware parameters, calibration, and last-known read status | `200` |
| `GET` | `/api/v1/sensors/{id}` | Perform a fresh read of one sensor | `200`; `404` if `{id}` is unknown; `503` if reading fails |
| `GET` | `/api/v1/readings` | Perform a fresh read of all configured sensors | `200` if all or some succeed (with failures in `errors`); `503` if all fail |
| `GET` | `/api/v1/history` | Read historical JSONL records from the configured `logging.file` (time range, sensor filter, downsampling) | `200`; `400` for invalid parameters; `503` on log I/O errors |
| `GET` | `/` | Web dashboard HTML page (static assets at `/style.css` and `/app.js`) | `200` (HTML/CSS/JS) |
| `OPTIONS` | Any path | CORS preflight; returns `{}` with `Access-Control-Allow-Methods: GET, OPTIONS` | `200` |
| `GET` | Unmatched paths (such as `/index.html`, `/favicon.ico`, `/unknown`) | Not found | `404` |
| `POST`/`PUT`/`DELETE`/`PATCH` | Any path | Method not allowed; includes `Allow: GET, OPTIONS` | `405` |

### `GET /api/v1/health`

Synthetic example:

```json
{
  "status": "ok",
  "version": "0.1.0",
  "uptime_seconds": 12.345
}
```

### `GET /api/v1/sensors/{id}`

With `altitude_m` set to `100.0`, synthetic values look like:

```json
{
  "sensor": "bme280",
  "driver": "bme280",
  "timestamp": "2026-01-01T12:00:00+00:00",
  "values": {
    "temperature_c": 25.0,
    "pressure_hpa": 1013.25,
    "humidity_percent": 50.0,
    "pressure_sea_level_hpa": 1025.35
  }
}
```

- `timestamp` is an ISO 8601 local-time string with timezone offset, to second precision, generated after the sensor read finishes.
- `pressure_sea_level_hpa` is present only when `altitude_m` is non-null.

A DHT11 sensor's `values` contain only temperature and humidity (synthetic example):

```json
{
  "sensor": "living_dht11",
  "driver": "dht11",
  "timestamp": "2026-01-01T12:00:00+00:00",
  "values": {
    "temperature_c": 25.0,
    "humidity_percent": 50.0
  }
}
```

If reading fails (`503`), the body looks like:

```json
{
  "error": "failed to read sensor 'bme280': <reason>",
  "sensor": "bme280"
}
```

An unknown `id` returns `404` with a body such as `{"error": "sensor '<id>' not found"}`, and other unmatched GET paths return `{"error": "not found"}`.

### `GET /api/v1/readings`

Partial-success synthetic example (one working sensor, one failing sensor):

```json
{
  "readings": [
    {
      "sensor": "indoor",
      "driver": "bme280",
      "timestamp": "2026-01-01T12:00:00+00:00",
      "values": {
        "temperature_c": 25.0,
        "pressure_hpa": 1013.25,
        "humidity_percent": 50.0
      }
    }
  ],
  "errors": [
    {
      "sensor": "outdoor",
      "error": "[Errno 121] Remote I/O error"
    }
  ]
}
```

### `GET /api/v1/sensors`

Each array element has the following structure (status fields reflect the most recent read attempt):

```json
{
  "sensors": [
    {
      "id": "bme280",
      "driver": "bme280",
      "log_enabled": true,
      "available": true,
      "last_error": null,
      "last_read_at": "2026-01-01T12:00:00+00:00",
      "interface": "i2c",
      "bus": 1,
      "address": "0x77",
      "calibration": {
        "enabled": true,
        "temp_offset": 0.0,
        "pressure_offset": 0.0,
        "humidity_offset": 0.0,
        "rh_temp_compensation": true,
        "altitude_m": null
      }
    }
  ]
}
```

For an SPI sensor the hardware fields are `"interface": "spi"`, `"bus": 0`, `"chip_select": 0`, `"max_speed_hz": 1000000`, and `"spi_mode": 0` (no `"address"`). A DHT11 (GPIO) sensor returns `"interface": "gpio"`, `"gpio_chip": 0`, `"pin": 4` (no `"bus"` or `"address"`), with `"pressure_offset": 0.0` and `"altitude_m": null` in `calibration`. The other status and `calibration` fields are the same as above.

Status semantics:

- `available` is `true` when there is no recorded error from the most recent read attempt.
- `last_error` holds the latest exception message if the last read failed, otherwise `null`.
- `last_read_at` is the timestamp of the last **successful** read; it remains at the previous successful timestamp after a failed read, or `null` if no read has succeeded yet.

### `GET /api/v1/history`

Reads historical records from the server-configured `logging.file` (a JSONL file). **The endpoint only ever reads `logging.file` from configuration and never accepts a file path from the client**, so it cannot be used to read arbitrary server files. When `logging.file` is not configured it returns `200` with `"enabled": false` and an empty `series` (not an error).

Optional query parameters:

| Parameter | Type / default | Description |
|---|---|---|
| `sensor` | string, no filter by default | Return only records for this sensor `id`; omit to return all sensors grouped by id |
| `hours` | float, `24` | Relative window length in hours; must be `> 0` and `<= 8784` (366 days). Window end is `end` (or current time when omitted) |
| `start` / `end` | ISO 8601 string or numeric epoch seconds, unset | Explicit inclusive bounds. An explicit `start` overrides `hours`; giving only `end` defaults `start` to 24 hours before `end`. `start > end` returns `400` |
| `limit` | integer, `1200` | Maximum points per sensor, range `1`–`10000`. Larger series are downsampled with LTTB so physical metrics stay time-aligned and selected points are real samples |

Tip: when passing ISO timestamps with timezone offsets in curl, URL-encode `+` as `%2B`, or use `Z` / epoch seconds to avoid escaping issues.

Synthetic response example:

```json
{
  "enabled": true,
  "interval_seconds": 300.0,
  "start": 1767265200.0,
  "end": 1767268800.0,
  "sensor": "bme280",
  "limit": 1200,
  "total_matched": 1,
  "returned": 1,
  "truncated": false,
  "series": {
    "bme280": [
      {
        "ts": 1767268800.0,
        "values": {
          "temperature_c": 25.0,
          "humidity_percent": 50.0,
          "pressure_hpa": 1013.25
        }
      }
    ]
  }
}
```

- `ts` is epoch seconds (float, UTC) and `values` contains only finite numeric fields. Malformed JSON lines, records missing required fields, and `NaN`/`Infinity` values are safely skipped.
- Scanning proceeds backward from the end of the file in chunks (at most 64 MiB or 200,000 matched raw records by default), so huge logs are never loaded into memory all at once. If a scan cap stops the scan before the full requested window is covered, the response reports `"truncated": true`.
- If multiple lines share the same `ts` for one sensor, the later line in the file wins. Points in each `series` array are sorted by `ts` ascending.

### `GET /` (Web dashboard)

The root path `/` serves the dashboard HTML page directly (`text/html; charset=utf-8`), with static assets at `/style.css` and `/app.js`. The HTML response carries a strict `Content-Security-Policy` allowing only same-origin scripts/styles and same-origin fetches plus `data:` images, and disallowing inline scripts and inline styles. Outside `/`, `/style.css`, `/app.js`, and `/api/v1/...` endpoints, all other GET paths (including `/api/v1/ui`, `/index.html`, `/unknown`, `/api/v2/readings`) return `404`.

## Web dashboard

Open `http://<device-address>:<port>/` in a browser (startup stderr also prints `Web UI: http://.../`). The dashboard is served entirely by Sensor Nexus itself and **needs no internet access to CDNs, fonts, or chart libraries**, making it well suited to isolated LANs and Raspberry Pi deployments.

### Current readings

- Large, high-contrast value cards with units (temperature, humidity, pressure, plus sea-level pressure automatically when `altitude_m` is configured; numeric fields from other drivers also get cards automatically; DHT11 shows only temperature and humidity cards and never flashes a pressure placeholder before the first reading). Each card footer shows the delta from the previous successful reading.
- Top strip includes the sensor selector (with multiple sensors, switching updates current readings, live curves, and history together, and each sensor’s live buffer is kept separately in page memory), hardware/logging summary (I2C shows address and `I²C <bus>`; SPI shows `SPI <bus>.<chip_select>`; GPIO/DHT11 shows `GPIO <gpio_chip>:<pin>`), status dot, last-updated time, and next-update countdown.
- On a read failure or network outage an alert banner appears and the last known values stay visible (marked as last known / slightly dimmed) instead of flashing blanks. Status returns to online automatically once reads succeed.

### Live trend curves

- **Updates every 5 seconds by default** by polling `/api/v1/readings` and accumulating samples in browser memory (nothing extra is written to disk).
- **Adjustable interval**: dropdown presets of `1`, `2`, `5` (default), `10`, `15`, `30`, `60`, and `300` seconds, plus Pause/Resume and Refresh now (manual refresh also works while paused without resuming auto-refresh). When DHT11 is polled every `1` second or refreshed rapidly by hand, the driver still paces start signals at least ~1.1 s apart (sleeping briefly if needed) to protect the sensor and return fresh readings.
- **Adjustable window**: 5m, 15m (default), 30m, 1h, 2h; metric chips toggle individual curves on or off.
- Each physical metric is plotted in its own single-unit Y-axis panel (so °C, %RH, and hPa scales never flatten one another), showing latest, min, avg, and max. Supports mouse hover, touch scrubbing, and keyboard navigation (arrow keys / `Home` / `End` / `Esc`) for exact timestamp and value lookup. Long data gaps (outages) break the line instead of bridging with a straight line.
- Polling pauses automatically when the browser tab is hidden (reducing I2C traffic and power use) and refreshes immediately when the tab becomes visible again.

### Historical curves

- Reads the server-configured `logging.file` JSONL log. The page shows the configured logging interval and matched vs returned point counts.
- **Time ranges**: presets for 1 hour, 6 hours, 24 hours (default), 7 days, and 30 days, plus a Custom start/end picker with inline validation errors. Includes a manual Reload history button and an optional Auto-update toggle (piggybacks on live polls with a minimum gap guard).
- LTTB downsampling and scan-cap truncation are indicated in the meta line when active.
- If `logging.file` is unset, the history section shows a friendly explanation with config and CLI examples while live readings and live curves continue to work.

### Chinese/English and light/dark themes

- The `中文 | EN` switch translates every label, metric name, chart title, and tooltip. The theme button toggles between light and dark themes (native dropdowns, datetime pickers, and scrollbars follow `color-scheme` too).
- On the first visit with no saved preference, language defaults to Chinese when the browser language starts with `zh` (English otherwise) and theme follows the system `prefers-color-scheme`.
- Preferences are saved in `localStorage` (keys prefixed with `sensor-nexus.ui.`: language, theme, refresh interval, live window, history range, selected sensor) and restored on reload. If storage is unavailable, preferences simply apply to the current page session.
- Text colors meet WCAG AA 4.5:1 contrast and animations respect `prefers-reduced-motion`.

## Data logging format (JSONL)

When `logging.file` is set to a path:

1. `DataLogger.start()` opens (and creates if needed) the file in append mode.
2. If an existing non-empty file does not end with `\n`, a newline is written first so subsequent JSON objects stay on separate lines.
3. The background thread writes an initial record immediately on start, then waits `interval_seconds` and repeats. Scheduling uses a monotonic clock to avoid cumulative drift; if the loop falls behind schedule, the next run is rescheduled relative to the current time.
4. Each successful, `log_enabled: true` sensor produces one compact JSON line with the same structure as `GET /api/v1/sensors/{id}`:

   ```json
   {"sensor": "bme280", "driver": "bme280", "timestamp": "2026-01-01T12:00:00+00:00", "values": {"temperature_c": 25.0, "pressure_hpa": 1013.25, "humidity_percent": 50.0}}
   ```

5. If a sensor fails to read during a periodic log pass, an error is printed to stderr and other sensors are still recorded. File write errors are also caught in the background loop and logged to stderr, and logging retries on the next interval. DHT11 log lines have the same envelope as HTTP readings with only `temperature_c` and `humidity_percent` in `values`; the history API and historical charts handle per-sensor metric sets naturally.

Operational notes:

- The logger keeps the file handle open for the lifetime of the process. If an external tool rotates logs by renaming the file, restart `sensor-nexus` afterward (or use a rotation mechanism such as `copytruncate` that writes through the existing inode), otherwise the process continues writing to the renamed inode.
- `PrivateTmp=true` in the default systemd unit gives the service a private `/tmp` namespace. Avoid using `/tmp/...` for persistent service logs under systemd (the `/tmp` example in Quick start is for foreground manual runs); use a dedicated directory such as `/var/log/sensor-nexus/` whose ownership permits the service user to write to it.

## Deploying on a Raspberry Pi (systemd)

These commands are run on the target Raspberry Pi. Deployment never automatically stops or replaces unrelated processes occupying the HTTP port.

### Option 1: Use the installation script

Copy the project to the Pi (for example, from a workstation; replace `<user>` and `<pi-host>` with the target username and host):

```bash
rsync -av --exclude '__pycache__' ./ <user>@<pi-host>:~/sensor-nexus/
```

Then on the Pi:

```bash
cd ~/sensor-nexus
sudo ./deploy/install.sh
# Or, after checking the config, install and immediately start/restart the service:
sudo ./deploy/install.sh --start
```

`install.sh` must run as root and behaves as follows:

1. Checks that `python3` exists and that `import smbus2` succeeds; if `smbus2` is missing, it runs `apt-get update` and installs `python3-smbus2`. It also checks `spidev` (for SPI) and `gpiod` (for DHT11 GPIO) and tries to apt-install `python3-spidev` / `python3-libgpiod` when missing; if those optional packages cannot be installed it only prints a warning without aborting, so single-interface (e.g. I2C-only or GPIO-only) deployments are not broken.
2. Installs `sensor_nexus/` into `/opt/sensor-nexus/` (replacing `/opt/sensor-nexus/sensor_nexus` and removing `__pycache__` directories) and copies `README.md` there if present.
3. Creates `/etc/sensor-nexus/config.json` from `config.example.json` **only if it does not already exist**. The installer never overwrites or modifies an existing config file.
4. Copies `deploy/sensor-nexus.service` to `/etc/systemd/system/sensor-nexus.service` (overwriting that unit file), runs `systemctl daemon-reload`, and enables `sensor-nexus.service` to start at boot. Drop-in overrides in `/etc/systemd/system/sensor-nexus.service.d/` are left intact.
5. Checks with `ss` whether the configured TCP port is already listening and prints a warning if so, without killing or stopping the process using it.
6. Without `--start`, leaves service start/restart to you. If a new version of the code is installed over an already-running service, run `sudo systemctl restart sensor-nexus` (or pass `--start`) so the running process picks up the new code.

After confirming the configuration and making sure the configured TCP port is free, start the service and inspect its status:

```bash
sudo systemctl start sensor-nexus
systemctl status sensor-nexus --no-pager -l
journalctl -u sensor-nexus -f
```

In another terminal, verify the endpoints (replace `8000` if you configured a different port):

```bash
curl -s http://127.0.0.1:8000/api/v1/health
curl -s http://127.0.0.1:8000/api/v1/sensors
curl -s http://127.0.0.1:8000/api/v1/sensors/bme280
```

### Option 2: Manual deployment

```bash
sudo mkdir -p /opt/sensor-nexus /etc/sensor-nexus
sudo cp -r sensor_nexus README.md /opt/sensor-nexus/
# First deployment only; omit the next line if you already have a tuned config:
sudo cp config.example.json /etc/sensor-nexus/config.json
sudoedit /etc/sensor-nexus/config.json
sudo cp deploy/sensor-nexus.service /etc/systemd/system/sensor-nexus.service
sudo systemctl daemon-reload
sudo systemctl enable --now sensor-nexus
```

Manual deployment also requires `python3-smbus2` to be installed for the system Python in advance (plus `python3-spidev` and SPI enabled in `raspi-config` when using SPI, or `python3-libgpiod` when using DHT11 — no I2C/SPI or reboot needed for DHT11).

### Default systemd unit behavior

`deploy/sensor-nexus.service` sets:

- `WorkingDirectory=/opt/sensor-nexus`
- `ExecStart=/usr/bin/python3 -m sensor_nexus --config /etc/sensor-nexus/config.json`
- `User=root`, `Group=root`
- `Restart=always`, `RestartSec=5`
- Hardening options `NoNewPrivileges=true`, `PrivateTmp=true`, and `ProtectHome=true`

Because `Restart=always` restarts on clean or unclean exits and `RestartSec=5` waits five seconds between attempts, any persistent startup error (bad permissions, port conflict, invalid config, or `strict_startup: true` sensor failure) shows up in `systemctl status` as `activating (auto-restart)` with `Result: exit-code`.

### Running as a non-root user

Running as `root` avoids extra permission setup, but an unprivileged service account/user is also supported. Using a systemd drop-in avoids having your overrides overwritten when `install.sh` re-copies the unit file:

1. Add the target user to the group(s) for the interface(s) you use (`i2c` for I2C, `spi` for SPI, `gpio` for GPIO/DHT11) and verify `/dev/i2c-1`, `/dev/spidev0.0`, or `/dev/gpiochip0` (your configured device node) is accessible to that group:

   ```bash
   sudo usermod -aG i2c,spi,gpio <user>   # keep only the groups for interfaces you use
   ls -l /dev/i2c-* /dev/spidev* /dev/gpiochip*
   ```

2. Create a drop-in with `sudo systemctl edit sensor-nexus.service`:

   ```ini
   [Service]
   User=<user>
   Group=<user>
   SupplementaryGroups=i2c spi gpio
   ProtectHome=false
   ```

   - `SupplementaryGroups` ensures access to device nodes without requiring a login session: `i2c` for `/dev/i2c-*`, `spi` for `/dev/spidev*`, and `gpio` for `/dev/gpiochip*`. Keep only the group(s) for the interfaces you use.
   - `ProtectHome=false` is required if `logging.file` is under `/home/...`; with the default `ProtectHome=true`, systemd makes home directories inaccessible to the service even when filesystem permissions look correct.

3. If `logging.file` is under `/var/log`, use a dedicated subdirectory owned by the service user rather than placing files directly in root-owned `/var/log` (example using `<user>`):

   ```bash
   sudo install -d -o <user> -g <user> -m 0755 /var/log/sensor-nexus
   ```

   Then set `"logging": {"file": "/var/log/sensor-nexus/data.jsonl", "interval_seconds": 300}` in `/etc/sensor-nexus/config.json`. Make sure any pre-existing log file at that path is also owned by or writable by `<user>`.

4. Reload systemd and restart, then verify health and readings:

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl restart sensor-nexus.service
   systemctl status sensor-nexus.service --no-pager -l
   journalctl -u sensor-nexus.service -n 50 --no-pager
   ```

## Local testing and development

The test suite uses Python's built-in `unittest`, in-memory fake `SMBus` / `SpiDev` / `gpiod` (v1 and v2 bindings) objects, and synthetic pulse timestamps. It needs none of `smbus2`, `spidev`, or `gpiod`, nor physical I2C/SPI/GPIO hardware, and runs in about 5–15 seconds because of subprocess and timeout tests.

Run commands from the repository root (tests import `tests.fake_smbus` and sibling helpers as a package):

```bash
# Full suite
python3 -m unittest discover -v

# One test module
python3 -m unittest tests.test_bme280 -v
python3 -m unittest tests.test_dht11 -v

# One test method
python3 -m unittest tests.test_bme280.BME280DriverTests.test_chip_id_mismatch_raises_and_closes_bus

# Show CLI help without installing
python3 -m sensor_nexus --help

# Run on an ephemeral localhost port (without hardware, default non-strict startup still serves HTTP; reads return 503)
python3 -m sensor_nexus --host 127.0.0.1 --port 0
```

Coverage includes: BME280 register initialization order (`CTRL_HUM` before `CTRL_MEAS` on each forced-mode cycle), calibration register parsing and sign extension, Bosch reference compensation vectors (ADC `519888` → `25.08°C`), forced-mode timing and timeouts, I2C disconnect/reconnect retries, SPI command-byte read/write bits and burst lengths (data immediately after command byte, no extra dummy byte), SPI dummy-read interface latching and chip-ID verification, SPI mode/speed/chip-select validation and reconnects, I2C vs SPI config mutual exclusions and CLI merge/conflict rules, DHT11 frame decoding (decimal digits, negative temperatures, missing preamble edges, jitter, checksum/range/ambiguous-pulse rejection), DHT11 `gpiod` 1.6 and 2.x adapter behavior (back-to-back re-request, wait-before-read, line reconfiguration, pull-up fallback, `line_seqno` overflow detection, idempotent cleanup), minimum sample interval and retry pacing, DHT11 config and GPIO field exclusions, partial-metric `Calibration.apply`, Magnus RH compensation and sea-level pressure formulas, JSONL appending and per-sensor error isolation, REST routes, status codes, and headers, Web static assets with strict CSP and `Content-Length` keep-alive, non-`/api/v1/` paths returning 404, chunked backward history reading, malformed line skipping, downsampling and truncation flags, zh/en i18n key consistency, and strict vs non-strict startup plus SIGTERM cleanup.

No pytest, linter, formatter, type checker, Makefile, or CI workflow is configured in this repository; use `unittest` directly.

## Extending with a new sensor driver

1. Create a module under `sensor_nexus/sensors/` and subclass `Sensor` from `sensor_nexus/sensors/base.py`.
2. Set the class attribute `driver` (for example `driver = "my_sensor"`) and implement:
   - `_read_values(self) -> dict[str, float]` — perform a fresh measurement and return calibrated physical-value fields only (do **not** include `timestamp`; `Sensor.read()` wraps your dict as `{sensor, driver, timestamp, values}`). Apply calibration as appropriate for the driver.
   - `_describe_hardware(self) -> dict` — return static hardware metadata such as `bus` and `address`. This method is called while holding `self._lock` and **must not perform I/O** or reacquire the same non-reentrant lock.
   - Optionally override `close(self)` to release underlying resources (the base implementation is a no-op and does not acquire the lock itself; if you add locking, remember `self._lock` is non-reentrant) and `_describe_calibration(self) -> dict` if calibration metadata should appear in `GET /api/v1/sensors`.
3. Register a class or factory callable in `DRIVERS` in `sensor_nexus/sensors/__init__.py`. `create_sensor` invokes it as `driver(cfg, **non-None factory kwargs)` (passing only non-`None` values from `bus_factory`, `spi_factory`, and `gpio_factory`), and `SensorConfig` automatically validates `driver in DRIVERS`. If you introduce a new interface type or driver-specific top-level keys (like DHT11's `pin` and `gpio_chip`), also update allowed-key sets, interface/field exclusivity, and validation in `config.py`, plus CLI flags and `sensors` conflict checks.
4. Respect these project invariants:
   - Keep third-party hardware libraries such as `smbus2`, `spidev`, and `gpiod` out of module-level imports. Import them lazily inside default factory functions, and support dependency injection (for example `bus_factory`, `spi_factory`, and `gpio_factory` arguments) so tests run on machines without hardware libraries or hardware.
   - Import `SensorConfig` only under `if TYPE_CHECKING:` inside `sensor_nexus/sensors/`. `sensor_nexus/config.py` imports `DRIVERS` from `sensor_nexus.sensors` at runtime, so a runtime import back to `SensorConfig` creates a circular import.
   - Remember that both `_read_values` and `_describe_hardware` are called with `self._lock` held.
5. Add unit tests using a fake bus or fake GPIO. If your sensor lacks pressure or other metrics, make sure its calibration path and `Calibration.apply()` return only the metrics that driver actually outputs.

## Project invariants worth knowing

- Web dashboard lives at root `/` (static assets `/style.css`, `/app.js`) alongside `/api/v1/...` JSON routes; other unmatched GET paths return `404`, and `POST`/`PUT`/`DELETE`/`PATCH` return `405`.
- Apart from lazily imported `smbus2` (I2C), `spidev` (SPI), and `gpiod` (GPIO) used to talk to hardware, runtime dependencies stay stdlib-only (`dependencies = []` in `pyproject.toml`); the Web frontend is also pure HTML/CSS/JS with zero external scripts, styles, fonts, or chart CDNs.
- In BME280 forced mode, `CTRL_HUM` is written before `CTRL_MEAS` on every cycle. On I/O errors the bus handle is closed and reopened for one retry, then `SensorError` is raised (identical for I2C and SPI).
- BME280 SPI protocol essentials: register writes send `[reg & 0x7F, value]`; register reads do one `xfer2([reg | 0x80] + [0x00] * n)` with CS held low for the whole list and use `resp[1:]` (byte 0 is clocked during the command byte; there is **no** extra dummy byte after the command on BME280, unlike BMP3xx). CS goes high between separate `xfer2` calls. On SPI open, `mode`/`max_speed_hz`/`bits_per_word = 8` are set first, then a `CHIP_ID` dummy read switches the chip from power-on I2C mode to SPI before the real `CHIP_ID == 0x60` check.
- DHT11 uses `python3-libgpiod` with automatic 1.6.x vs 2.x API detection: v1 must never call `set_direction_*` on an edge-event line, must release and immediately re-request `LINE_REQ_EV_BOTH_EDGES` back-to-back, and must `event_wait` before reading; decoding syncs on the ~80 us response high pulse so a missing first falling edge is tolerated. DHT11 emits only `temperature_c` and `humidity_percent` and paces start signals at least ~1.1 s apart.
- `Calibration.apply()` returns physical value keys for the metrics present in `raw` only (DHT11 has no `pressure_hpa` or `pressure_sea_level_hpa`); `Sensor.read()` wraps them with `sensor`, `driver`, and `timestamp`.
- `DataLogger.start()` records immediately in its background thread and then waits `interval_seconds`. `record_once()` serializes writes with `_write_lock`.
- SIGTERM handling raises `KeyboardInterrupt` on the main thread so `serve_forever()` unwinds through `finally` cleanup (stopping the logger, closing the HTTP server, and closing sensors) instead of deadlocking on `server.shutdown()` from a signal handler.
- Version numbers live in both `pyproject.toml` (`project.version`) and `sensor_nexus/__init__.py` (`__version__`) and must be updated together when releasing.
