# Sensor Nexus

[中文](README.md) | English

A lightweight sensor Web API and monitoring dashboard for Raspberry Pi and other Linux devices. Built on Python's standard-library HTTP server, it requires Python 3.10+ and needs no web framework or virtual environment. `smbus2` (I2C), `spidev` (SPI), and `gpiod` (GPIO) are imported lazily only when used; all other runtime code uses only the standard library.

Supported hardware includes **Bosch BME280** (I2C or 4-wire SPI; temperature, pressure, and humidity), **Aosong DHT11** (GPIO single-bus; temperature and humidity; compatible with `python3-libgpiod` 1.6.x and 2.x), and **Maxim/Dallas DS18B20** (1-Wire bus; temperature; uses the kernel `w1-gpio` + `w1_therm` sysfs interface with no extra Python libraries). Multiple instances can be mixed in one service.

## Features at a glance

- **Multiple sensors and calibration**: mix I2C, SPI, GPIO, and 1-Wire devices with temperature/humidity/pressure offsets, Magnus-formula humidity compensation for temperature offsets, and ISA sea-level pressure conversion.
- **Offline Web dashboard**: current readings, live trends, and historical trends at `/`, with Chinese/English switching and light/dark themes and zero external CDN dependencies.
- **Unified REST API**: `/api/v1/...` endpoints over HTTP/1.1 keep-alive with CORS and `Cache-Control: no-store` enabled by default.
- **JSONL logging and history queries**: periodic append-only logging where one failing sensor does not block others; time-range filtering and LTTB downsampling for history.
- **Resilient operation**: BME280 reconnect/retry on read errors, DHT11 retries paced by a minimum sampling interval, DS18B20 CRC-checked retries, strict or non-strict startup checks, and systemd deployment.
- **Flexible configuration**: JSON config files, CLI overrides, and explicitly imported flat calibration JSON files (never loaded implicitly).

## Quick start

Run the commands below from the repository root with Python 3.10+. For full wiring tables, driver details, and more launch examples, see [Hardware and OS preparation](docs/en/hardware.md) and [Quick start and CLI examples](docs/en/getting-started.md).

### 1. Prepare hardware and dependencies

Use **3.3 V logic levels** for every sensor. On Raspberry Pi OS:

| Interface | OS setup and dependencies | Check |
|---|---|---|
| BME280 I2C | Enable I2C in `sudo raspi-config`; run `sudo apt install -y python3-smbus2 i2c-tools` | `i2cdetect -y 1` (confirm whether the address is `0x76` or `0x77`) |
| BME280 SPI | Enable SPI in `sudo raspi-config`; run `sudo apt install -y python3-spidev`; module must expose CSB and SDO | `ls -l /dev/spidev*` (SPI cannot be enumerated with `i2cdetect`) |
| DHT11 GPIO | Run `sudo apt install -y python3-libgpiod gpiod`; no I2C/SPI or device-tree change needed | `gpiodetect`, `gpioinfo` |
| DS18B20 1-Wire | Add `dtoverlay=w1-gpio` to `/boot/firmware/config.txt` (or `/boot/config.txt`) and reboot; no Python library needed | `ls /sys/bus/w1/devices/` (a `28-*` directory appears) |

- **DHT11 pull-up and pin numbering**: `pin` is the **BCM GPIO number**, not the physical pin number. DATA needs a 4.7 kΩ–10 kΩ pull-up to **3.3 V** (usually built into 3-pin modules) and must never be pulled up directly to 5 V. Do not enable `dtoverlay=dht11`, which lets the kernel driver claim the pin.
- **DHT11 gpiochip**: header pins may belong to different gpiochips on different Pi models (such as Raspberry Pi 5). Check with `gpiodetect` / `gpioinfo` and set `gpio_chip` (default `0`).
- **DS18B20 device tree rule is the opposite of DHT11**: DS18B20 **requires** `dtoverlay=w1-gpio` (default BCM GPIO4 / physical Pin 7, or `dtoverlay=w1-gpio,gpiopin=N` for another pin) so the kernel handles 1-Wire timing; do not set `pin`/`gpio_chip` in the JSON config — select a specific sensor with `rom` instead. DQ (DATA) needs an external **4.7 kΩ pull-up to 3.3 V** (one shared pull-up for the whole 1-Wire bus even with multiple DS18B20s wired in parallel) and must never be pulled up to 5 V. When multiple DS18B20s share one 1-Wire bus, set `rom` (such as `"28-000000123456"`) on each sensor entry.
- **Non-root execution**: add the user or service to `i2c`, `spi`, and/or `gpio` as required for I2C/SPI/GPIO device nodes. DS18B20 reads `/sys/bus/w1/devices/28-*/w1_slave`, which is world-readable (`0444`) by default and needs no extra group.

### 2. Start the service

```bash
# Defaults: BME280 on I2C bus 1, address 0x77; HTTP on 0.0.0.0:8000
python3 -m sensor_nexus

# JSON configuration file (recommended for multiple sensors or systemd)
cp config.example.json config.json
python3 -m sensor_nexus --config config.json

# CLI examples: SPI BME280 (SPI0 CE0), DHT11 on BCM GPIO4, or DS18B20 on 1-Wire
python3 -m sensor_nexus --interface spi --bus 0 --chip-select 0
python3 -m sensor_nexus --driver dht11 --pin 4 --gpio-chip 0
python3 -m sensor_nexus --driver ds18b20 --rom 28-000000123456
```

`strict_startup` defaults to `false`: if a sensor is temporarily unreadable, HTTP still starts with a warning and read endpoints return `503` until it recovers. Use `--strict-startup` or `"strict_startup": true` to abort startup on a failed sensor self-check instead.

> Once a config file defines `sensors`, single-sensor CLI overrides such as `--driver`, `--bus`, `--pin`, `--rom`, or offset flags are rejected. Edit the individual sensor entries instead.

### 3. Open the UI and API

Open `http://127.0.0.1:8000/` in a browser (replace the host with your Pi's address remotely), or run:

```bash
curl -s http://127.0.0.1:8000/api/v1/health
curl -s http://127.0.0.1:8000/api/v1/readings
```

Historical curves require JSONL logging via `logging.file` (or `--log-file`).

## Configuration overview

This is a valid mixed-sensor example (keep only the entries you actually have). The bundled `config.example.json` contains only one I2C BME280 by default:

```json
{
  "server": { "host": "0.0.0.0", "port": 8000, "strict_startup": false },
  "logging": { "file": null, "interval_seconds": 300 },
  "sensors": [
    { "id": "indoor", "driver": "bme280", "interface": "i2c", "bus": 1, "address": "0x77" },
    { "id": "desk", "driver": "dht11", "interface": "gpio", "pin": 4, "gpio_chip": 0 },
    { "id": "pipe", "driver": "ds18b20", "interface": "w1", "rom": "28-000000123456" }
  ]
}
```

Key rules:

- `id` must match `[A-Za-z0-9_-]+` and be unique. Unknown keys and non-boolean values for boolean fields are rejected.
- I2C uses `bus` (default `1`) and `address` (default `"0x77"`). SPI uses `bus` (default `0`), `chip_select`, `max_speed_hz`, and `spi_mode` (`0` or `3` only) and rejects `address`. GPIO (DHT11) uses `pin` (required) and `gpio_chip` and rejects `bus` and `address`. 1-Wire (DS18B20) uses optional `rom` and rejects `bus`, `address`, `pin`, and `gpio_chip`.
- DHT11 does not support pressure offset or altitude conversion (`pressure_offset` must be `0.0`, `altitude_m` must be `null`). DS18B20 measures temperature only: non-zero `pressure_offset`, non-zero `humidity_offset`, and non-null `altitude_m` are all rejected. Sea-level pressure conversion for `altitude_m` still applies when `calibration.enabled: false`.
- Precedence is **explicit CLI flags > config file > built-in defaults**.

See [Configuration and CLI reference](docs/en/configuration.md) for every field, calibration rules, merge details, and CLI flags.

## HTTP API overview

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/health` | Process liveness, version, and uptime |
| `GET` | `/api/v1/sensors` | Configured sensors, hardware parameters, and latest read status |
| `GET` | `/api/v1/sensors/{id}` | Live read of one sensor (`404` for unknown `id`, `503` on read failure) |
| `GET` | `/api/v1/readings` | Live read of all sensors (`200` with `errors` on partial success, `503` if all fail) |
| `GET` | `/api/v1/history` | History read from server-configured `logging.file` (never accepts a client file path) |
| `GET` | `/` | Web dashboard (static assets at `/style.css` and `/app.js`) |

The API accepts only `GET` plus CORS preflight `OPTIONS`. Other unmatched GET paths return `404`, and `POST`/`PUT`/`DELETE`/`PATCH` return `405`. See [HTTP API](docs/en/api.md) for response schemas, query parameters, and status codes, and [Web dashboard](docs/en/web-dashboard.md) for UI usage.

## Deployment and testing

On the target Raspberry Pi, the recommended installer requires root, never overwrites an existing `/etc/sensor-nexus/config.json`, and never kills processes occupying the HTTP port:

```bash
sudo ./deploy/install.sh --start
systemctl status sensor-nexus --no-pager -l
journalctl -u sensor-nexus -f
```

See [Deployment and troubleshooting](docs/en/deployment.md) for manual installation, systemd hardening, non-root drop-ins, and common errors.

Tests need neither hardware nor hardware libraries (full suite takes about 5–15 seconds):

```bash
python3 -m unittest discover -v
```

## Documentation

| Document | Contents |
|---|---|
| [Quick start and CLI examples](docs/en/getting-started.md) | CLI overrides, I2C/SPI/GPIO/1-Wire launch examples, flat calibration imports |
| [Hardware and OS preparation](docs/en/hardware.md) | Wiring tables, pull-ups and voltage limits, bus setup, dependencies, permissions, driver behavior |
| [Configuration and CLI reference](docs/en/configuration.md) | All config fields, interface validation, calibration, precedence, CLI flags, JSONL format |
| [HTTP API](docs/en/api.md) | Routes, status codes, headers, JSON examples, history query parameters |
| [Web dashboard](docs/en/web-dashboard.md) | Live/historical trends, interactions, language and theme controls |
| [Deployment and troubleshooting](docs/en/deployment.md) | Installer, manual deployment, systemd, non-root execution, common errors |
| [Development and extending](docs/en/development.md) | Architecture and layout, tests, adding sensor drivers, project invariants |

Full documentation index: [docs/en/README.md](docs/en/README.md).
