# Configuration and CLI Reference

[Back to README](../../README-en.md) · Language: [中文](../configuration.md) / English

Related: [Hardware](hardware.md) · [HTTP API](api.md) · [Troubleshooting](deployment.md#troubleshooting)

---

## Configuration file and general rules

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

## `server` fields

| Field | Type / default | Description |
|---|---|---|
| `host` | string, `"0.0.0.0"` | HTTP bind address; must be a non-empty string |
| `port` | integer, `8000` | HTTP port in `0`–`65535`; `0` binds an ephemeral port (mainly useful for tests) |
| `strict_startup` | boolean, `false` | If `true`, a failed startup sensor read aborts startup with exit code 1; if `false`, HTTP starts anyway and sensor reads are retried on demand |

### What `strict_startup` does and does not control

- With `strict_startup: true`, after constructing sensor objects the process checks them sequentially with `read()`, stopping at the first failure. If any sensor fails, all created sensors are closed, `Error: sensor startup check failed: ...` is written, and the process exits with status `1` before serving HTTP.
- With `strict_startup: false` (the default), the same startup warm-up `read()` is still attempted for each sensor so initial status is populated. Failures only print a `Warning: sensor '<id>' not readable at startup: ...` line to stderr. The HTTP server still starts, and subsequent requests attempt fresh reads.
- Runtime retry behavior is independent of `strict_startup`: the BME280 driver closes and reopens the bus and retries once on read errors, DHT11 tries up to 4 times paced by its minimum sampling interval, and DS18B20 tries up to 3 times on CRC/parse/power-on-reset readings; endpoints return `503` while a sensor remains unreadable. Once the hardware recovers, subsequent requests succeed without restarting the service.
- `strict_startup` only controls startup sensor read checks. It does **not** make configuration errors, HTTP port bind failures, or data-logger file open/permission errors non-fatal; those always abort startup.

Under systemd with `Restart=always` and `RestartSec=5` (the defaults in this repository), `strict_startup: true` plus an unreadable sensor causes the service to exit and be restarted every 5 seconds until the sensor becomes readable. With `strict_startup: false`, the HTTP API stays up and exposes health/status endpoints while sensor-reading endpoints report failures.

## `logging` fields

| Field | Type / default | Description |
|---|---|---|
| `file` | string or `null`, `null` | Path of the JSONL file to append to; `null` disables file logging (and makes Web historical curves unavailable). `~` is expanded and relative paths are resolved against the process working directory; absolute paths are recommended for services |
| `interval_seconds` | number, `300` | Seconds between background log records; must be greater than `0` |

Logging startup behavior:

- If `logging.file` is set, its parent directory is created with `os.makedirs(..., exist_ok=True)`, and the file is opened in append mode **before** `serve_forever()` starts.
- Opening the file requires write permission on the file (if it already exists) or on its parent directory (if it must be created). Running as a non-root user and pointing `logging.file` directly into a root-owned directory such as `/var/log` will fail with `Permission denied`.
- If the data logger cannot start, the process closes the HTTP server socket and sensors and exits with `Error: cannot start data logger: ...` (exit code 1), regardless of `strict_startup`.

## `sensors` array elements

Mix multiple BME280 (different I2C buses/addresses or SPI buses/chip-selects), DHT11 (different GPIO pins or gpiochips), and DS18B20 (different `rom` IDs on the same or different 1-Wire buses) in one config across I2C, SPI, GPIO, and 1-Wire (`w1`), each with its own `id`, calibration parameters, and `log_enabled` flag.

`sensors`, when present, must be a non-empty array with unique `id` values. Each element supports:

| Field | Type / default | Description |
|---|---|---|
| `id` | string, required | Instance identifier matching `^[A-Za-z0-9_-]+$`; used in URLs and JSON output |
| `driver` | string, `"bme280"` | Driver name; must be registered in `sensor_nexus.sensors.DRIVERS` (`"bme280"`, `"dht11"`, or `"ds18b20"`) |
| `interface` | string; defaults to `"i2c"` for `bme280`, `"gpio"` for `dht11`, `"w1"` for `ds18b20` | Interface: `"i2c"`, `"spi"`, `"gpio"`, or `"w1"`. `bme280` allows only `"i2c"`/`"spi"`, `dht11` allows only `"gpio"`, and `ds18b20` allows only `"w1"`; mismatches raise `ValueError` |
| `bus` | integer, `1` for I2C, `0` for SPI | Bus number `>= 0`: maps to `/dev/i2c-<bus>` for I2C and the bus part of `/dev/spidev<bus>.<chip_select>` for SPI. Defaults to `1` (I2C) or `0` (SPI) when omitted. **Not used for `gpio` or `w1`**: specifying `bus` explicitly (including explicit `null`) with either of those interfaces in JSON is rejected |
| `address` | string or integer, `"0x77"` | I2C slave address in range `0x03`–`0x77` as a hex string (`"0x76"`), decimal integer (`118`), or decimal string (`"118"`); booleans are rejected. **I2C only**: specifying `address` explicitly with `interface: "spi"`, `"gpio"`, or `"w1"` is rejected |
| `chip_select` | integer, `0` for SPI | SPI chip-select (device) number in range `0`–`255` — the `<chip_select>` in `/dev/spidev<bus>.<chip_select>` (CE0 -> `0`, CE1 -> `1`). **Only settable with `interface: "spi"`** |
| `max_speed_hz` | integer, `1000000` | SPI clock in Hz, range `1`–`10000000` (BME280 maximum SPI clock is 10 MHz). **Only settable with `interface: "spi"`** |
| `spi_mode` | integer, `0` | SPI mode: `0` (CPOL=0, CPHA=0) or `3` (CPOL=1, CPHA=1); BME280 does not support modes 1/2. **Only settable with `interface: "spi"`** |
| `pin` | integer, required for GPIO | BCM GPIO number (gpiochip line offset) in range `0`–`1023`, strictly an integer (booleans rejected). **Only allowed — and required — with `interface: "gpio"` (DHT11)**; non-null values on I2C/SPI/W1 raise `ValueError` |
| `gpio_chip` | integer, `0` | GPIO chip index (`0` -> `/dev/gpiochip0`, `1` -> `/dev/gpiochip1`) in range `0`–`1023`, strictly an integer (booleans rejected). **Only settable with `interface: "gpio"`** |
| `rom` | string or `null`, `null` | 1-Wire ROM ID of a DS18B20; **only settable with `interface: "w1"` (DS18B20)**. Accepts `"28-000000123456"` (sysfs directory name), 12 hex serial digits (`"000000123456"`), or a 16 hex full ROM code starting with `"28"` (`"280000001234560b"`), all normalized to lowercase `"28-xxxxxxxxxxxx"`. Non-`28` family codes (such as `10-` or `22-`) or malformed strings raise `ValueError`. When omitted, the driver auto-selects only if exactly one `28-*` device is present on the bus; otherwise reads fail with an error asking for `rom` |
| `log_enabled` | boolean, `true` | Whether this sensor is included in periodic writes to `logging.file`; HTTP endpoints still expose it when `false` |
| `calibration` | object, defaults below | Per-instance calibration parameters (DHT11 only accepts default pressure calibration values; DS18B20 accepts only `temp_offset` among offsets — see below) |
| `options` | object, `{}` | Optional free-form dictionary for driver extensions; must be a JSON object. Built-in `bme280`, `dht11`, and `ds18b20` drivers currently ignore it (bus/GPIO/ROM settings use the dedicated fields above) |

Additional rules:

- `chip_select`, `max_speed_hz`, and `spi_mode` must be integers (booleans rejected) and are only accepted when `interface: "spi"`; providing any of them with `interface: "i2c"`, `"gpio"`, or `"w1"` raises `ValueError`. Conversely, `address` is rejected whenever `interface` is not `"i2c"` (`spi`, `gpio`, and `w1`).
- `pin` and `gpio_chip` are only allowed when `interface: "gpio"`, and `bus` is rejected for `gpio` and `w1` in JSON config files. Internally, `SensorConfig` objects for GPIO and 1-Wire (`w1`) normalize `bus` and `address` to `None` (and keep `pin` and `gpio_chip` as `None` on `w1`).
- `rom` is only allowed when `interface: "w1"`. Setting `rom` on `bme280` or `dht11` is rejected (and `ds18b20` itself only accepts `interface: "w1"`). Which GPIO pin a DS18B20 uses is decided by the kernel `dtoverlay=w1-gpio` overlay (`gpiopin=N`), not by `pin` in JSON config.
- In `GET /api/v1/sensors`, I2C sensors report `"interface": "i2c"`, `"bus"`, and `"address"` as a lowercase two-digit hex string such as `"0x76"` (even if configured as a decimal integer). SPI sensors report `"interface": "spi"`, `"bus"`, `"chip_select"`, `"max_speed_hz"`, and `"spi_mode"`, without `"address"`. GPIO sensors report `"interface": "gpio"`, `"gpio_chip"`, and `"pin"`, without `"bus"` or `"address"`. DS18B20 (1-Wire) sensors report `"interface": "w1"`, `"rom"`, and `"w1_path"` (default `"/sys/bus/w1/devices"`), without `"bus"`, `"address"`, `"pin"`, or `"gpio_chip"`. When `rom` is not configured, `"rom"` in `describe()` is the ROM auto-detected on the most recent successful read (`null` before any successful read) — a convenient way to look up the ROM and pin it in config.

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

Single-sensor DS18B20 example (`interface` omitted defaults to `"w1"`; omit `rom` to auto-detect when only one DS18B20 is present):

```json
{
  "sensors": [
    {
      "id": "pipe_temp",
      "driver": "ds18b20",
      "rom": "28-000000123456",
      "log_enabled": true,
      "calibration": {
        "enabled": true,
        "temp_offset": 0.0
      }
    }
  ]
}
```

When several DS18B20s share one 1-Wire bus, give each one its `rom` (from `ls /sys/bus/w1/devices/`). DS18B20 entries can also be mixed with BME280 and DHT11 in the same `sensors` array:

```json
{
  "sensors": [
    { "id": "indoor_bme280", "driver": "bme280", "interface": "i2c", "bus": 1, "address": "0x77" },
    { "id": "desk_dht11", "driver": "dht11", "pin": 17 },
    { "id": "pipe_in", "driver": "ds18b20", "rom": "28-000000123456" },
    { "id": "pipe_out", "driver": "ds18b20", "rom": "28-000000abcdef" }
  ]
}
```

> **Note:** `config.example.json` in this repository intentionally keeps only one I2C BME280 so fresh installs without a DHT11 or DS18B20 do not poll unwired buses or pins. Add DHT11 or DS18B20 entries to `sensors` as shown above when wiring one.

## `calibration` fields

temperature, pressure, and humidity offsets; Magnus-formula relative-humidity compensation for temperature offsets (water-vapor partial pressure held constant); and sea-level pressure (QNH) calculation from site altitude using the ISA formula. `Calibration.apply()` processes only the metrics present in the reading: DHT11 supports temperature/humidity offsets and humidity temperature compensation, but not pressure offset or altitude conversion (non-zero `pressure_offset` and non-null `altitude_m` are rejected at config time). DS18B20 supports temperature offset only and rejects non-zero `pressure_offset`, non-zero `humidity_offset`, and non-null `altitude_m` at config time.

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

**Calibration differences for DS18B20:**

- DS18B20 `values` contain only `temperature_c` (no humidity, pressure, or sea-level pressure), rounded to two decimal places like other sensors. The chip supports 9/10/11/12-bit resolution (default 12-bit is 0.0625 °C steps, handled by the kernel driver), so finer native steps can appear as values such as `21.38` after rounding to two decimals.
- `temp_offset` and `enabled` work normally. Because `values` has no humidity, `rh_temp_compensation` has no effect on output and `humidity_offset` must stay `0` (non-zero values are rejected at config time, see below) to catch copy-paste mistakes early.
- DS18B20 has no pressure or humidity sensor, so `pressure_offset` must be `0.0`, `humidity_offset` must be `0.0` (non-zero raises `ValueError`), and `altitude_m` must be `null` (non-null raises `ValueError`). Keeping `pressure_offset: 0.0`, `humidity_offset: 0.0`, and `altitude_m: null` in a shared template block is fine.

## Configuration precedence and merge rules

Overall precedence for corresponding settings is: **explicit CLI arguments > configuration file > built-in defaults**.

- **General overrides:** `--host`, `--port`, and `--log-interval` override their config-file counterparts when explicitly provided. `--log-file` overrides `logging.file` when explicitly given; when omitted, the config file's `logging.file` (including `null`) is kept, and `log_file` from a calibration file is used as a fallback only if there is still no logging path. `--strict-startup` can force `strict_startup` to `true`, but there is no CLI flag to force a config-file `strict_startup: true` back to `false`.
- **Implicit default sensor:** when the configuration has no `sensors` array (including no `--config`, a regular config without `sensors`, or a flat calibration document), a default BME280 sensor is created (`driver: "bme280"`, `id: "bme280"`, `interface: "i2c"`, `bus: 1`, `address: "0x77"`); passing `--driver dht11` or `--driver ds18b20` creates an implicit DHT11 (`id` defaults to `"dht11"`, `interface` to `"gpio"`) or implicit DS18B20 (`id` defaults to `"ds18b20"`, `interface` to `"w1"`) instead. The following single-sensor CLI options apply to it:
  - `--driver`, `--sensor-id`, `--bus`, `--address`, `--interface`, `--chip-select`, `--max-speed-hz`, `--spi-mode`, `--pin`, `--gpio-chip`, `--rom`
  - `--calibration-file` (imports a flat calibration JSON file)
  - `--temp-offset`, `--pressure-offset`, `--humidity-offset`, `--altitude`, `--no-rh-temp-comp`, `--no-calibration`
- **SPI constraints for the implicit sensor:** with `--interface spi`, `bus` defaults to `0`, `chip_select` defaults to `0`, `max_speed_hz` to `1000000`, and `spi_mode` to `0`. `--interface spi` and `--address` are mutually exclusive (`ValueError`); `--chip-select`, `--max-speed-hz`, and `--spi-mode` only work with `--interface spi` (not standalone without `--interface spi`, and not with I2C, GPIO, or `w1`). For the implicit default sensor `interface` is only set via the `--interface` CLI flag — a top-level `"interface"` key in a JSON config file is not mapped to the implicit sensor (use a `sensors` array to configure `interface` in JSON).
- **GPIO / DHT11 constraints for the implicit sensor:** with `--driver dht11`, `interface` defaults to `"gpio"`; `pin` is required (`--pin`) and `gpio_chip` defaults to `0` (`--gpio-chip`). `--interface gpio` is mutually exclusive with `--address`, `--bus`, `--chip-select`, `--max-speed-hz`, and `--spi-mode`. `--pin` and `--gpio-chip` only work with the `gpio` interface (so they cannot be combined with BME280). With `--driver dht11`, non-zero `--pressure-offset` and `--altitude` are also rejected, as are flat calibration files containing non-zero `pressure_offset` or non-null `altitude_m`.
- **1-Wire / DS18B20 constraints for the implicit sensor:** with `--driver ds18b20`, `interface` defaults to `"w1"` and `rom` is optional (`--rom`; when omitted it auto-selects only if exactly one `28-*` device is on the bus). `--interface w1` is mutually exclusive with `--address`, `--bus`, `--pin`, `--gpio-chip`, and all SPI flags. `--rom` only applies when `interface` is `w1` (so it cannot be used with the default BME280). With `--driver ds18b20`, non-zero `--pressure-offset`, non-zero `--humidity-offset`, and `--altitude` are rejected (`--pressure-offset 0` and `--humidity-offset 0` are fine). Flat calibration files with non-default pressure, humidity, or altitude values are likewise rejected for an implicit DS18B20.
- **Explicit `sensors` array conflicts:** if the configuration file contains `sensors`, passing `--driver`, `--sensor-id`, `--bus`, `--address`, `--interface`, `--chip-select`, `--max-speed-hz`, `--spi-mode`, `--pin`, `--gpio-chip`, `--rom`, `--temp-offset`, `--pressure-offset`, `--humidity-offset`, `--altitude`, `--no-rh-temp-comp`, or `--no-calibration` is rejected (`load_config` raises `ValueError`, and the CLI exits with an error) to avoid silently modifying multiple sensor instances. Put these settings in each sensor's JSON entry instead.
- **Special case for `--calibration-file`:** it imports a flat calibration file into the implicit default sensor and may contain calibration keys plus `log_file` / `log_interval_seconds`; any other keys are rejected. Combining it with a config file that defines `sensors` does **not** trigger the conflict above, but its calibration keys are not applied to the instances in `sensors` (configure `calibration` on each multi-sensor entry instead); only `log_file` / `log_interval_seconds` still act as logging fallbacks with the precedence described above. Also, combining a flat-calibration `--config` with `--calibration-file` is rejected.
- **No implicit calibration loading:** the program never reads calibration JSON from the home directory or any default location automatically; it must be specified explicitly via `--config`, `--calibration-file`, or calibration CLI flags.
- **Flat calibration JSON via `--config`:** a JSON document is treated as flat calibration when it has no `sensors` key and contains at least one calibration key or `log_file` / `log_interval_seconds`. Its calibration keys map to the default sensor and its `log_file` / `log_interval_seconds` map to logging configuration. Such a document cannot contain any other top-level keys (including `server` or `logging` sections); use a standard structure with `sensors` for multi-sensor or full configurations.

## CLI reference

Run `python3 -m sensor_nexus --help` for the canonical help output.

| Option | Meaning |
|---|---|
| `--config PATH` | Load JSON configuration from `PATH` |
| `--host HOST`, `--port PORT` | Override HTTP bind host and port (`0`–`65535`) |
| `--strict-startup` | Force startup sensor checks to be fatal on read failure |
| `--driver {bme280,dht11,ds18b20}` | Driver for the implicit default sensor (default `bme280`; with `dht11`, defaults `interface` to `gpio` and `id` to `dht11`; with `ds18b20`, defaults `interface` to `w1` and `id` to `ds18b20`; not for `sensors` configs) |
| `--sensor-id ID` | `id` for the implicit default sensor (defaults to the driver name `bme280` / `dht11` / `ds18b20`; not for `sensors` configs) |
| `--bus N` | I2C/SPI bus number for the implicit default sensor (default `1` for I2C, `0` for SPI; not for GPIO or `w1` interface) |
| `--address ADDR` | I2C address for the implicit default sensor, hex (`0x76`) or decimal (`118`); cannot be combined with `--interface spi`, `gpio`, or `w1` |
| `--interface {i2c,spi,gpio,w1}` | Interface for the implicit default sensor (default `i2c`, `gpio` when `--driver dht11`, or `w1` when `--driver ds18b20`; not for `sensors` configs) |
| `--chip-select N` | SPI chip-select number for the implicit default sensor (default `0`, range `0`–`255`; requires `--interface spi`) |
| `--max-speed-hz HZ` | SPI clock in Hz for the implicit default sensor (default `1000000`, range `1`–`10000000`; requires `--interface spi`) |
| `--spi-mode MODE` | SPI mode for the implicit default sensor, `0` (default) or `3` (requires `--interface spi`) |
| `--pin N` | BCM GPIO number (line offset) for DHT11 (range `0`–`1023`; required with `--driver dht11`) |
| `--gpio-chip N` | gpiochip index for DHT11 (default `0` -> `/dev/gpiochip0`, range `0`–`1023`; GPIO interface only) |
| `--rom ROM` | 1-Wire ROM ID for DS18B20 (such as `28-000000123456`; 12-hex serial or 16-hex full ROM also accepted; `w1` interface only; optional when only one DS18B20 is on the bus) |
| `--calibration-file PATH` | Import a flat calibration JSON file for the implicit default sensor |
| `--temp-offset X`, `--pressure-offset X`, `--humidity-offset X` | Override calibration offsets (implicit default sensor) |
| `--altitude METERS` | Set `altitude_m` (implicit default sensor) |
| `--no-rh-temp-comp` | Disable temperature-based RH compensation (implicit default sensor) |
| `--no-calibration` | Set `calibration.enabled` to `false` (implicit default sensor); `altitude_m` still applies if set |
| `--log-file PATH` | Append JSONL records to `PATH` (overrides `logging.file`) |
| `--log-interval SECONDS` | Override `logging.interval_seconds` (must be `> 0`) |
| `--version` | Print the package version and exit |

## Data logging format (JSONL)

When `logging.file` is set to a path:

1. `DataLogger.start()` opens (and creates if needed) the file in append mode.
2. If an existing non-empty file does not end with `\n`, a newline is written first so subsequent JSON objects stay on separate lines.
3. The background thread writes an initial record immediately on start, then waits `interval_seconds` and repeats. Scheduling uses a monotonic clock to avoid cumulative drift; if the loop falls behind schedule, the next run is rescheduled relative to the current time.
4. Each successful, `log_enabled: true` sensor produces one compact JSON line with the same structure as `GET /api/v1/sensors/{id}`:

   ```json
   {"sensor": "bme280", "driver": "bme280", "timestamp": "2026-01-01T12:00:00+00:00", "values": {"temperature_c": 25.0, "pressure_hpa": 1013.25, "humidity_percent": 50.0}}
   ```

5. If a sensor fails to read during a periodic log pass, an error is printed to stderr and other sensors are still recorded. File write errors are also caught in the background loop and logged to stderr, and logging retries on the next interval. DHT11 log lines have the same envelope as HTTP readings with only `temperature_c` and `humidity_percent` in `values`; DS18B20 log lines have only `temperature_c` in `values`. The history API and historical charts handle per-sensor metric sets naturally.

Operational notes:

- The logger keeps the file handle open for the lifetime of the process. If an external tool rotates logs by renaming the file, restart `sensor-nexus` afterward (or use a rotation mechanism such as `copytruncate` that writes through the existing inode), otherwise the process continues writing to the renamed inode.
- `PrivateTmp=true` in the default systemd unit gives the service a private `/tmp` namespace. Avoid using `/tmp/...` for persistent service logs under systemd (the `/tmp` example in Quick start is for foreground manual runs); use a dedicated directory such as `/var/log/sensor-nexus/` whose ownership permits the service user to write to it.

## Troubleshooting

See [Deployment and troubleshooting](deployment.md#troubleshooting) for configuration errors, port conflicts, permission problems, unreadable sensors, DHT11 timing errors, and DS18B20 1-Wire errors.
