# sensor-nexus

[中文](README.md) | English

A lightweight HTTP API service for sensors on Raspberry Pi and other Linux devices. It uses Python's standard-library HTTP server and [`smbus2`](https://pypi.org/project/smbus2/) for I2C access, with no web framework or virtual environment required on the target device. It requires Python 3.10 or newer and is designed to run directly with the system Python on Raspberry Pi OS.

Currently supported hardware:

- **Bosch BME280** temperature, barometric pressure, and relative humidity sensor over I2C (`driver: "bme280"`). The driver verifies chip ID `0x60`, so BMP280 or other I2C sensors are not accepted by this driver.

The codebase is organized as a small driver-plugin architecture for adding other sensors later.

## Features

- **BME280 forced-mode driver**: performs an on-demand measurement per read, checks chip ID `0x60`, applies Bosch's floating-point compensation formulas, and uses 2x temperature, 16x pressure, and 1x humidity oversampling with IIR filter coefficient 16. On I/O errors it closes the bus, reopens it, and retries once before raising `SensorError`. Access is protected by locks for multi-threaded HTTP use.
- **Calibration and environmental conversions**: temperature, humidity, and pressure offsets; optional Magnus-formula relative-humidity compensation for temperature offsets (water-vapor partial pressure held constant); sea-level pressure (QNH) calculation from site altitude using an ISA formula.
- **Multiple sensor instances**: configure several BME280 instances on different buses or I2C addresses, each with its own `id`, calibration parameters, and `log_enabled` flag.
- **Unified JSON REST API**: versioned `/api/v1/...` routes served over HTTP/1.1 with `Content-Length`, `Content-Type: application/json; charset=utf-8`, CORS (`Access-Control-Allow-Origin: *`), and `Cache-Control: no-store`. Unmatched routes return 404.
- **Periodic JSONL data logging**: a background thread appends readings at a fixed interval. At logging time, one sensor's read failure is reported to stderr (journald under systemd) and does not block other sensors from being recorded.
- **Flexible execution**: run directly from a source checkout without installing, or deploy with the provided systemd unit and installation script. Flat calibration JSON files with calibration and logging fields can be imported.

## Project layout

```text
sensor-nexus/
├── sensor_nexus/               # Python package (can be run directly with python3 -m sensor_nexus)
│   ├── cli.py                  # CLI arguments, startup sequence, signal handling, graceful shutdown
│   ├── config.py               # JSON config loading, CLI merging, validation, flat calibration import
│   ├── calibration.py          # Offsets, Magnus humidity compensation, ISA sea-level pressure
│   ├── http_server.py          # ThreadingHTTPServer and REST request handler
│   ├── datalogger.py           # Background periodic JSONL writer
│   └── sensors/
│       ├── base.py             # Sensor ABC, SensorError, unified reading/status envelopes
│       ├── bme280.py           # BME280 I2C driver and compensation math
│       └── __init__.py         # Driver registry DRIVERS and create_sensor factory
├── deploy/
│   ├── sensor-nexus.service    # systemd unit template
│   └── install.sh              # Installer to run on the target Raspberry Pi
├── tests/                      # Standard-library unittest suite with an in-memory fake SMBus
├── config.example.json         # Example JSON configuration
└── pyproject.toml              # Package metadata; requires Python >= 3.10
```

## Hardware and OS preparation (Raspberry Pi)

### 1. Wiring (I2C, 3.3 V logic)

| BME280 pin | Raspberry Pi physical pin | Notes |
|---|---|---|
| VCC / VIN | Pin 1 (3.3V) | If using a 5 V-tolerant breakout board with its own regulator, follow that board's specifications |
| GND | Pin 6 (GND) | Ground |
| SDA | Pin 3 (GPIO2 / SDA1) | I2C data |
| SCL | Pin 5 (GPIO3 / SCL1) | I2C clock |
| SDO | Open/high for `0x77`, GND for `0x76` | Selects the I2C slave address on most modules; check your breakout board's labeling |

### 2. Enable I2C and install dependencies

```bash
sudo raspi-config          # Interface Options -> I2C -> Enable (then reboot if prompted)
sudo apt update
sudo apt install -y python3-smbus2 i2c-tools
i2cdetect -y 1             # Verify an address such as 76 or 77 appears on bus 1
```

Always check the real bus and address on the target hardware rather than assuming `0x77`. If an address has no device attached, reads typically fail with `Errno 121 Remote I/O error`.

Runtime code uses only the Python standard library except for `smbus2`, which is imported lazily when a BME280 bus is first opened. On Raspberry Pi OS, install it with apt as shown above. In environments where pip is used, the optional extra `pip install '.[bme280]'` installs `smbus2>=0.4`.

### 3. Permissions for non-root execution

By default the systemd unit runs as `root`. To run it as an unprivileged user, add that user to the `i2c` group and ensure `/dev/i2c-*` is owned by `root:i2c` with mode `0660`:

```bash
sudo usermod -aG i2c <user>
```

The user must re-login (or the service must be restarted with the supplementary group configured in systemd) for group membership to apply. See [Running as a non-root user](#running-as-a-non-root-user) for the systemd settings.

## Quick start

Run these commands from the repository root. No installation step is needed for development or manual runs, but the target host must have `smbus2` installed to communicate with real hardware.

### 1. Run with defaults

```bash
python3 -m sensor_nexus
```

Defaults: HTTP `0.0.0.0:8000`, one BME280 with `id` `bme280` on I2C bus `1` at address `0x77`, `strict_startup` disabled, and file logging disabled.

Check it from another terminal:

```bash
curl -s http://127.0.0.1:8000/api/v1/health
curl -s http://127.0.0.1:8000/api/v1/sensors/bme280
```

### 2. Override parameters from the CLI or import a flat calibration file

All numeric calibration values below are synthetic examples:

```bash
python3 -m sensor_nexus \
  --host 0.0.0.0 --port 8000 \
  --bus 1 --address 0x76 \
  --temp-offset 0.5 --pressure-offset -1.0 --humidity-offset 2.0 \
  --altitude 100.0 \
  --log-file /tmp/sensor-nexus-data.jsonl --log-interval 60
```

To import a flat calibration JSON file instead of individual offset flags:

```bash
python3 -m sensor_nexus --calibration-file /tmp/calibration.json
```

The flat calibration file may contain `enabled`, `temp_offset`, `pressure_offset`, `humidity_offset`, `rh_temp_compensation`, and `altitude_m`. If it also contains `log_file` or `log_interval_seconds`, `log_file` is used unless `--log-file` is given, and `log_interval_seconds` is used unless `--log-interval` is given.

The program **never** loads a calibration file implicitly. Calibration JSON files must be supplied explicitly through `--config` or `--calibration-file`, or set via calibration CLI flags.

### 3. Run with a JSON configuration file

```bash
cp config.example.json /tmp/sensor-nexus-config.json
# Edit /tmp/sensor-nexus-config.json as needed, then:
python3 -m sensor_nexus --config /tmp/sensor-nexus-config.json
```

## Configuration

A complete single-sensor configuration is shown in `config.example.json`:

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

Unknown keys inside `server`, `logging`, each `sensors[i]` entry, and each `calibration` object are rejected with an `Error: invalid configuration: ...` message. Boolean fields must be JSON booleans (`true` or `false`), not `0` or `1`.

### `server` fields

| Field | Type / default | Description |
|---|---|---|
| `host` | string, `"0.0.0.0"` | HTTP bind address; must be a non-empty string |
| `port` | integer, `8000` | HTTP port in `0`–`65535`; `0` binds an ephemeral port (mainly useful for tests) |
| `strict_startup` | boolean, `false` | If `true`, a failed startup sensor read aborts startup with exit code 1; if `false`, HTTP starts anyway and sensor reads are retried on demand |

#### What `strict_startup` does and does not control

- With `strict_startup: true`, after constructing sensor objects the process checks them sequentially with `read()`, stopping at the first failure. If any sensor fails, all created sensors are closed, `Error: sensor startup check failed: ...` is written, and the process exits with status `1` before serving HTTP.
- With `strict_startup: false` (the default), the same startup warm-up read is still attempted for each sensor so initial status is populated. Failures only print a `Warning: sensor '<id>' not readable at startup: ...` line to stderr. The HTTP server still starts, and subsequent requests attempt fresh reads.
- Runtime retry behavior is independent of `strict_startup`: sensor I/O errors are retried once inside the BME280 driver, and endpoints return `503` while a sensor remains unreadable. Once the hardware recovers, subsequent requests succeed without restarting the service.
- `strict_startup` only controls startup sensor reads. It does **not** make configuration errors, HTTP port bind failures, or data-logger file open/permission errors non-fatal; those always abort startup.

Under systemd with `Restart=always` and `RestartSec=5` (the defaults in this repository), `strict_startup: true` plus an unreadable sensor causes the service to exit and be restarted every 5 seconds until the sensor becomes readable. With `strict_startup: false`, the HTTP API stays up and exposes health/status endpoints while sensor-reading endpoints report failures.

### `logging` fields

| Field | Type / default | Description |
|---|---|---|
| `file` | string or `null`, `null` | Path of the JSONL file to append to; `null` disables file logging. `~` is expanded and relative paths are resolved against the process working directory; absolute paths are recommended for services |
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
| `driver` | string, `"bme280"` | Driver name; must be registered in `sensor_nexus.sensors.DRIVERS` (currently only `"bme280"`) |
| `bus` | integer, `1` | I2C bus number, `>= 0` (e.g. `1` corresponds to `/dev/i2c-1`) |
| `address` | string or integer, `"0x77"` | I2C address as a `"0x..."` hex string or decimal integer/string in range `0x03`–`0x77`; booleans are rejected |
| `log_enabled` | boolean, `true` | Whether this sensor is included in periodic writes to `logging.file`; HTTP endpoints still expose it when `false` |
| `calibration` | object, defaults below | Per-instance calibration parameters |
| `options` | object, `{}` | Optional free-form dictionary accepted by the schema for driver extensions; must be a JSON object. The built-in `bme280` driver currently ignores it |

In `GET /api/v1/sensors`, hardware `address` is always reported as a lowercase two-digit hexadecimal string such as `"0x76"` or `"0x77"`, even if the configuration used a decimal integer.

### `calibration` fields

| Field | Type / default | Description |
|---|---|---|
| `enabled` | boolean, `true` | Whether temperature/humidity/pressure offsets and humidity temperature compensation are applied |
| `temp_offset` | number, `0.0` | Temperature offset in °C: `displayed_temperature = raw_temperature + temp_offset` |
| `pressure_offset` | number, `0.0` | Station-pressure offset in hPa: `displayed_pressure = raw_pressure + pressure_offset` |
| `humidity_offset` | number, `0.0` | Relative-humidity offset in %RH, added after temperature compensation; result is clamped to `0`–`100` |
| `rh_temp_compensation` | boolean, `true` | When `enabled` is `true` and `temp_offset != 0`, recompute RH with the Magnus saturation-vapor-pressure formula so water-vapor partial pressure is preserved |
| `altitude_m` | number or `null`, `null` | Site altitude in meters. When set, adds `pressure_sea_level_hpa` (QNH via the ISA formula) to `values` |

All returned `values` numbers are rounded to two decimal places. Humidity from raw compensation is also clamped to `0`–`100`.

> **Note on `enabled: false` and `altitude_m`:** `altitude_m` conversion is independent of `enabled`. Even when `calibration.enabled` is `false` (so `temp_offset`, `pressure_offset`, and `humidity_offset` are ignored), setting `altitude_m` still adds `pressure_sea_level_hpa`, computed from the un-offset station pressure.

### Configuration precedence and merge rules

Precedence for corresponding settings is: **explicit CLI arguments > configuration file > built-in defaults**.

- `--host`, `--port`, and `--log-interval` override their config-file counterparts when explicitly provided. `--log-file` overrides `logging.file` when non-null; omitting it leaves `logging.file` (including `null`) unchanged. `--strict-startup` can force `strict_startup` to `true`, but there is no CLI flag to force a config-file `strict_startup: true` back to `false`.
- **Implicit default sensor:** when the configuration file does not contain a `sensors` array (and is not a flat calibration document), a single default BME280 sensor is created (`id: "bme280"`, `bus: 1`, `address: "0x77"`). The following single-sensor CLI options apply to it:
  - `--sensor-id`, `--bus`, `--address`
  - `--calibration-file` (imports a flat calibration JSON file)
  - `--temp-offset`, `--pressure-offset`, `--humidity-offset`, `--altitude`, `--no-rh-temp-comp`, `--no-calibration`
- **Explicit `sensors` array:** if the configuration file contains `sensors`, passing any of `--sensor-id`, `--bus`, `--address`, `--temp-offset`, `--pressure-offset`, `--humidity-offset`, `--altitude`, `--no-rh-temp-comp`, or `--no-calibration` raises `ValueError` to avoid silently modifying multiple sensor instances. Put these settings in each sensor's entry instead.
- Use `--calibration-file` for importing into the implicit default sensor. For multi-sensor configurations with a `sensors` array, specify each sensor's `calibration` object directly in the JSON file.
- **Flat calibration JSON:** passing a flat calibration JSON file directly with `--config` is supported when it has no `sensors` key and contains calibration or logging fields (`temp_offset`, `log_file`, etc.). Its calibration keys and `log_file` / `log_interval_seconds` are mapped into the implicit default sensor configuration. Do not mix top-level calibration keys with nested `server` or `logging` sections; use a `sensors` array for new configurations.

### CLI reference

Run `python3 -m sensor_nexus --help` for the canonical help output.

| Option | Meaning |
|---|---|
| `--config PATH` | Load JSON configuration from `PATH` |
| `--host HOST`, `--port PORT` | Override HTTP bind host and port (`0`–`65535`) |
| `--strict-startup` | Force startup sensor checks to be fatal on read failure |
| `--sensor-id ID` | `id` for the implicit default sensor (not for `sensors` configs) |
| `--bus N` | I2C bus number for the implicit default sensor |
| `--address ADDR` | I2C address for the implicit default sensor, hex (`0x76`) or decimal (`118`) |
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

- `Error: invalid configuration: ...` — invalid JSON syntax, unknown section keys, duplicate/invalid sensor IDs, out-of-range port or address, non-boolean flags, or conflicting single-sensor CLI overrides with a `sensors` array.
- `Error: cannot start data logger: [Errno 13] Permission denied: ...` — the configured `logging.file` cannot be opened for append by the service user. Fix directory/file ownership or point `logging.file` to a directory writable by that user; `strict_startup: false` does not bypass this check.
- `Error: cannot bind HTTP server on ...: [Errno 98] Address already in use` — another process (for example an earlier service instance or a different web service) is already listening on that port. The installer intentionally does not kill processes on the port.
- `Warning: sensor '...' not readable at startup: ...` — with `strict_startup: false`, startup continues; verify `i2cdetect -y <bus>` and check that `address` matches the populated address and that the module is a BME280 (`chip ID 0x60`).

## HTTP API

All endpoints return JSON with these common headers:

- `Content-Type: application/json; charset=utf-8`
- `Content-Length: ...`
- `Cache-Control: no-store`
- `Access-Control-Allow-Origin: *`

The server uses HTTP/1.1 and `ThreadingHTTPServer`. Only `GET` and `OPTIONS` are API methods. Query strings are ignored when routing, and trailing slashes on known paths are tolerated.

| Method | Path | Description | Status codes |
|---|---|---|---|
| `GET` | `/api/v1/health` | Process liveness, version, and HTTP server uptime (does not guarantee sensors are readable) | `200` |
| `GET` | `/api/v1/sensors` | List configured sensors with hardware parameters, calibration, and last-known read status | `200` |
| `GET` | `/api/v1/sensors/{id}` | Perform a fresh read of one sensor | `200`; `404` if `{id}` is unknown; `503` if reading fails |
| `GET` | `/api/v1/readings` | Perform a fresh read of all configured sensors | `200` if all or some succeed (with failures in `errors`); `503` if all fail |
| `OPTIONS` | Any path | CORS preflight; returns `{}` with `Access-Control-Allow-Methods: GET, OPTIONS` | `200` |
| `GET` | Unmatched paths | Not found | `404` |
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

If reading fails (`503`), the body is:

```json
{
  "error": "failed to read sensor 'bme280': <reason>",
  "sensor": "bme280"
}
```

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

Status semantics:

- `available` is `true` when there is no recorded error from the most recent read attempt.
- `last_error` holds the latest exception message if the last read failed, otherwise `null`.
- `last_read_at` is the timestamp of the last **successful** read; it remains at the previous successful timestamp after a failed read, or `null` if no read has succeeded yet.

## Data logging format (JSONL)

When `logging.file` is set to a path:

1. `DataLogger.start()` opens (and creates if needed) the file in append mode.
2. If an existing non-empty file does not end with `\n`, a newline is written first so subsequent JSON objects stay on separate lines.
3. The background thread writes an initial record immediately on start, then waits `interval_seconds` and repeats. Scheduling uses a monotonic clock to avoid cumulative drift; if the loop falls behind schedule, the next run is rescheduled relative to the current time.
4. Each successful, `log_enabled: true` sensor produces one compact JSON line identical in shape to `GET /api/v1/sensors/{id}`:

   ```json
   {"sensor": "bme280", "driver": "bme280", "timestamp": "2026-01-01T12:00:00+00:00", "values": {"temperature_c": 25.0, "pressure_hpa": 1013.25, "humidity_percent": 50.0}}
   ```

5. If a sensor fails to read during a periodic log pass, an error is printed to stderr and other sensors are still recorded. File write errors are also caught in the background loop and logged to stderr, and logging retries on the next interval.

Operational notes:

- The logger keeps the file handle open for the lifetime of the process. If an external tool rotates logs by renaming the file, restart `sensor-nexus` afterward (or use a rotation mechanism such as `copytruncate` that writes through the existing inode), otherwise the process continues writing to the renamed inode.
- `PrivateTmp=true` in the default systemd unit gives the service a private `/tmp` namespace. Avoid using `/tmp/...` for persistent service logs under systemd; use a dedicated directory such as `/var/log/sensor-nexus/` whose ownership permits the service user to write to it.

## Deploying on a Raspberry Pi (systemd)

These commands are run on the target Raspberry Pi. Deployment never automatically stops or replaces unrelated processes occupying the HTTP port.

### Option 1: Use the installation script

Copy the project to the Pi (for example, from a workstation):

```bash
rsync -av --exclude '__pycache__' ./ <user>@<pi-host>:~/sensor-nexus/
```

Then on the Pi:

```bash
cd ~/sensor-nexus
sudo ./deploy/install.sh
# Or install and immediately start/restart the service:
sudo ./deploy/install.sh --start
```

`install.sh` must run as root and behaves as follows:

1. Checks that `python3` exists and that `import smbus2` succeeds; if `smbus2` is missing, it runs `apt-get update` and installs `python3-smbus2`.
2. Copies `sensor_nexus/` into `/opt/sensor-nexus/` (replacing `/opt/sensor-nexus/sensor_nexus` and removing `__pycache__` directories) and copies `README.md` there if present.
3. Creates `/etc/sensor-nexus/config.json` from `config.example.json` **only if it does not already exist**. An existing config file is never overwritten or modified by the installer.
4. Copies `deploy/sensor-nexus.service` to `/etc/systemd/system/sensor-nexus.service` (overwriting that unit file), runs `systemctl daemon-reload`, and enables `sensor-nexus.service` to start at boot. Drop-in overrides in `/etc/systemd/system/sensor-nexus.service.d/` are left intact.
5. Checks with `ss` whether the configured TCP port is already listening and prints a warning if so, without killing or stopping the process using it.
6. Without `--start`, leaves service start/restart to you. If a new version of the code is installed over an already-running service, run `sudo systemctl restart sensor-nexus` (or pass `--start`) so the running process picks up the new code.

After confirming the configuration and making sure the configured TCP port is free:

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
# First deployment only; omit this line if you already have a tuned config:
sudo cp config.example.json /etc/sensor-nexus/config.json
sudoedit /etc/sensor-nexus/config.json
sudo cp deploy/sensor-nexus.service /etc/systemd/system/sensor-nexus.service
sudo systemctl daemon-reload
sudo systemctl enable --now sensor-nexus
```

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

1. Add the target user to the `i2c` group and verify `/dev/i2c-1` (or your configured bus device) is accessible to that group:

   ```bash
   sudo usermod -aG i2c <user>
   ls -l /dev/i2c-*
   ```

2. Create a drop-in with `sudo systemctl edit sensor-nexus.service`:

   ```ini
   [Service]
   User=<user>
   Group=<user>
   SupplementaryGroups=i2c
   ProtectHome=false
   ```

   - `SupplementaryGroups=i2c` ensures access to `/dev/i2c-*` without requiring a login session.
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

The test suite uses Python's built-in `unittest` and in-memory fake `SMBus` objects. It needs neither `smbus2` nor physical I2C hardware and runs in about 5 seconds because of subprocess and timeout tests.

Run commands from the repository root (tests import `tests.fake_smbus` as a package):

```bash
# Full suite
python3 -m unittest discover -v

# One test module
python3 -m unittest tests.test_bme280 -v

# One test method
python3 -m unittest tests.test_bme280.BME280DriverTests.test_chip_id_mismatch_raises_and_closes_bus

# Show CLI help without installing
python3 -m sensor_nexus --help

# Run on an ephemeral localhost port (still requires hardware unless mocked)
python3 -m sensor_nexus --host 127.0.0.1 --port 0
```

Coverage includes: BME280 register initialization order (`CTRL_HUM` before `CTRL_MEAS` on each forced-mode cycle), calibration register parsing and sign extension, Bosch reference compensation vectors (`ADC 519888` -> `25.08°C`), forced-mode timing and timeouts, I2C disconnect/reconnect retries, Magnus RH compensation and sea-level pressure formulas, multi-sensor config merging and CLI conflicts, JSONL appending and per-sensor error isolation, REST routes/status codes/headers, and strict vs non-strict startup plus SIGTERM cleanup.

No pytest, linter, formatter, type checker, Makefile, or CI workflow is configured in this repository; use `unittest` directly.

## Extending with a new sensor driver

1. Create a module under `sensor_nexus/sensors/` and subclass `Sensor` from `sensor_nexus/sensors/base.py`.
2. Set the class attribute `driver` (for example `driver = "my_sensor"`). Implement:
   - `_read_values(self) -> dict[str, float]` — perform a fresh measurement and return calibrated physical-value fields only (do **not** include `timestamp`; `Sensor.read()` wraps your dict as `{sensor, driver, timestamp, values}`). Apply calibration as appropriate for the driver.
   - `_describe_hardware(self) -> dict` — return static hardware metadata such as `bus` and `address`. This method is called while holding `self._lock` and **must not perform I/O** (or call methods that acquire the same non-reentrant lock).
   - Optionally override `close(self)` to release hardware handles cleanly (called under `self._lock`) and `_describe_calibration(self) -> dict` if calibration metadata should appear in `GET /api/v1/sensors`.
3. Register the class/factory in `DRIVERS` in `sensor_nexus/sensors/__init__.py`. `SensorConfig` validates `driver in DRIVERS` automatically.
4. Respect these project invariants:
   - Keep third-party hardware libraries such as `smbus2` out of module-level imports. Import them lazily inside a default bus factory, and support dependency injection (for example a `bus_factory` argument) so tests run on machines without `smbus2` or hardware.
   - Import `SensorConfig` only under `if TYPE_CHECKING:` inside `sensor_nexus/sensors/`. `sensor_nexus/config.py` imports `DRIVERS` from `sensor_nexus.sensors` at runtime, so a runtime import back to `SensorConfig` creates a circular import.
   - Remember that both `_read_values` and `_describe_hardware` are called with `self._lock` held.
5. Add unit tests using a fake bus and update `config.py` allowed-key sets and validation only if your config format introduces new keys.

## Project invariants worth knowing

- `GET` serves only `/api/v1/...` routes; other GET paths return `404`.
- Runtime dependencies stay stdlib-only (`pyproject.toml` has `dependencies = []`) aside from the lazily imported `smbus2` needed to talk to I2C hardware.
- `Calibration.apply()` returns physical value keys only; `Sensor.read()` wraps them with metadata.
- `DataLogger.start()` records immediately in its background thread and then sleeps for `interval_seconds`. `record_once()` serializes writes with `_write_lock`.
- SIGTERM handling raises `KeyboardInterrupt` on the main thread so `serve_forever()` unwinds through `finally` cleanup (stopping the logger, closing the HTTP server, and closing sensors) instead of deadlocking on `server.shutdown()` from a signal handler.
- Version numbers live in both `pyproject.toml` (`project.version`) and `sensor_nexus/__init__.py` (`__version__`) and must be updated together when releasing.
