# Development and Extending

[Back to README](../../README-en.md) · Language: [中文](../development.md) / English

Related: [Configuration](configuration.md) · [HTTP API](api.md)

---

## Architecture overview

A lightweight HTTP API service for sensors on Raspberry Pi and other Linux devices. It is built with the **Python standard-library HTTP server + `smbus2` (I2C) / `spidev` (SPI) / `python3-libgpiod` (GPIO)**, requires no web framework or virtual environment, requires Python 3.10 or newer, and runs directly with the system Python on Raspberry Pi OS. Apart from `smbus2` / `spidev` / `gpiod` (needed to talk to hardware), runtime code uses only the Python standard library (`dependencies = []` in `pyproject.toml`), and all three hardware libraries are imported lazily when a sensor of that kind is first opened.

Supported hardware includes the **Bosch BME280** (temperature, barometric pressure, and relative humidity, `driver: "bme280"`) and the **Aosong DHT11** (temperature and relative humidity, `driver: "dht11"`). BME280 supports **I2C or 4-wire SPI** selected per sensor with the `interface` field (`"i2c"` or `"spi"`, default `"i2c"`) and verifies chip ID `0x60`, so BMP280 and other devices are not accepted. DHT11 connects over a **GPIO single-wire bus** (`interface: "gpio"`, chosen automatically when `interface` is omitted) using the system `python3-libgpiod` package, auto-compatible with libgpiod 1.6.x and 2.x Python bindings, with no device-tree overlay changes or reboot required. The codebase is organized as a driver-plugin architecture so more sensors can be added later.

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
├── docs/                       # Detailed documentation (English in docs/en/)
├── tests/                      # Standard-library unittest suite with fake SMBus, SpiDev, and gpiod v1/v2
├── config.example.json         # Example JSON configuration
└── pyproject.toml              # Package metadata; requires Python >= 3.10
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
