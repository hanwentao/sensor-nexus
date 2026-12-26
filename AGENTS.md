# AGENTS.md

## Privacy (never commit personal info)

Never write personal or machine-specific information into tracked files, docs, examples, tests, `AGENTS.md`, or commit messages:

- No real hostnames/machine names, usernames, personal home-directory paths, private/public IP addresses of user machines, credentials, or tokens.
- Do not record host-specific live deployment state (which machine runs which port/service, local drop-in configs) in repo files — describe only generic behavior.
- Do not copy real calibration offsets, site altitude, or live readings from real sensors into tests or docs; use generic synthetic values (e.g. `25.0` °C, `1013.25` hPa, `50.0` %RH, `altitude_m: 100.0`) and placeholder paths like `/tmp/...`.
- When inspecting or testing on real machines, keep their details in session context only; read-only inspect host files and never persist them into the repo or git history.

## Commands

Run from repo root (`tests/*` import `tests.fake_smbus` as a package):

- Full test suite: `python3 -m unittest discover -v` (takes ~5–15s due to subprocess and timeout tests; no `smbus2`, `spidev`, `gpiod`, or hardware needed).
- Single module: `python3 -m unittest tests.test_bme280 -v`
- Single test: `python3 -m unittest tests.test_bme280.BME280DriverTests.test_chip_id_mismatch_raises_and_closes_bus`
- Run service without installing: `python3 -m sensor_nexus --help` or `python3 -m sensor_nexus --host 127.0.0.1 --port 0`.
- No pytest, linter, formatter, typechecker, Makefile, or CI workflows are configured; do not invent lint/test commands.

## Architecture & code invariants

- Target Raspberry Pi OS hosts use system Python + apt `python3-smbus2` / `python3-spidev` / `python3-libgpiod` (no pip/venv assumed). Keep runtime `dependencies` stdlib-only. Keep `smbus2` import lazy inside `_default_bus_factory` (or injected via `bus_factory`), `spidev` lazy inside `_default_spi_factory` (or injected via `spi_factory`), and `gpiod` lazy inside `_load_gpiod` / `_default_gpio_factory` (or injected via `gpio_factory`); top-level `import smbus2`, `import spidev`, or `import gpiod` breaks tests on hosts without those packages.
- Circular-import trap: `sensor_nexus/config.py` imports `DRIVERS` from `sensor_nexus.sensors` at runtime. Modules under `sensor_nexus/sensors/` must import `SensorConfig` only under `if TYPE_CHECKING:`.
- New drivers: subclass `Sensor` (`_read_values`, `_describe_hardware`, optional `close`) and register in `sensors/__init__.py` `DRIVERS` (`SensorConfig` validates `driver in DRIVERS`). `create_sensor` passes only non-`None` `bus_factory`/`spi_factory`/`gpio_factory` kwargs to the driver constructor. Both `_read_values` and `_describe_hardware` run under `self._lock`, so `_describe_hardware` must not perform I/O.
- Result shape: `Calibration.apply()` returns physical value keys only for metrics present in `raw` (no `timestamp`, and no `pressure_hpa`/`pressure_sea_level_hpa` when pressure is absent); `Sensor.read()` wraps them in `{sensor, driver, timestamp, values}`.
- DHT11 (`driver: "dht11"`, `sensor_nexus/sensors/dht11.py`):
  - Uses `python3-libgpiod` over GPIO single-bus; `interface` defaults to `"gpio"` for DHT11 and `"i2c"` for BME280 when omitted. `pin` (BCM line offset, required for `gpio`) and `gpio_chip` (default `0` -> `/dev/gpiochipN`) are strict non-bool ints in `0`–`1023`; `bus` becomes `None` (explicit `bus` rejected on `gpio`) and `address` becomes `None`. `bme280` rejects `gpio`, `pin`, `gpio_chip`. DHT11 rejects non-zero `pressure_offset` and non-null `altitude_m` (zero `pressure_offset` and `null` `altitude_m` allowed).
  - Auto-detects `gpiod` v1 (1.6.x on Bookworm) vs v2 (2.x) via `hasattr(gpiod, "LineSettings")`. Do NOT call `set_direction_*`/`set_config` on a v1 `LINE_REQ_EV_BOTH_EDGES` line: kernel `lineevent` fds reject `SET_CONFIG` with `EINVAL`. `_GpiodLineV1` drives low via `LINE_REQ_DIR_OUT` (`default_val=0`), then on capture must call `line.release()` immediately followed by `line.request(type=gpiod.LINE_REQ_EV_BOTH_EDGES, ...)` with no Python work between them. Always call `line.event_wait(sec, nsec)` before `event_read_multiple()` (returns <=16 events; use `ev.sec`, `ev.nsec`, `gpiod.LineEvent.RISING_EDGE` — v1 has no `ev.timestamp`).
  - `_GpiodLineV2` uses `gpiod.Chip("/dev/gpiochipN")`, `chip.request_lines(..., event_buffer_size=128)`, and `req.reconfigure_lines({pin: gpiod.LineSettings(...)})` with enums from `gpiod.line.*` (not top-level `gpiod.Direction`). Set `output_value=Value.INACTIVE` on `OUTPUT` reconfigure to avoid a high glitch. Drain idle events before `drive_low()`, and enforce `line_seqno` continuity from last drained/read seq during capture. Cleanup is `req.release()` then `chip.close()` catching broad `Exception` (`ChipClosedError`/`RequestReleasedError` inherit `Exception`, not `OSError`, and double-`close()` on v2 `Chip` raises). Pull-up (`Bias.PULL_UP` / `LINE_REQ_FLAG_BIAS_PULL_UP`) failures on `EINVAL`/`ENOSYS`/`EOPNOTSUPP` fall back to no-bias config.
  - Decoder syncs on the ~80 us response high pulse (55–105 us window), tolerating a missed response-low falling edge `F1` (especially on v1 re-request). Rejects bit lows outside 15–105 us, ambiguous bit highs (40–60 us or out of 5–115 us), checksum mismatch, and humidity/temperature outside 0–100 % / -40–80 °C; handles `b1` decimal tenths and `b3 & 0x80` negative-temperature sign. `DHT11` enforces `min_interval_s` (default 1.1 s) before every start pulse including retries (`max_attempts` default 4), closes handle on any failed attempt, and bounds capture by deadline + max events + max polls so noisy pins cannot hang HTTP workers.
- Web dashboard is served at root `/` (`GET` also serves `/style.css`, `/app.js`). `/api/v1/ui` does not exist (404). Other unmatched GET paths (`/unknown`, `/non-api-path`, `/api/v2/readings`, etc.) also return 404 by design, and `POST`/`PUT`/`DELETE`/`PATCH` return 405.
- `http_server.py` uses HTTP/1.1 keep-alive: always send responses via `_send_json` or `_send_bytes` (both set `Content-Length`) or clients will hang.
- Web frontend (`sensor_nexus/web/`) must stay offline-friendly vanilla HTML/CSS/JS with zero external/CDN URLs and no inline `<script>`/`style=` in HTML (strict CSP). Package data is declared in `pyproject.toml` (`[tool.setuptools.package-data]`) and copied by `deploy/install.sh`. All `data-i18n` keys must exist in both `zh` and `en` (`tests/test_web_ui.py` checks parity).
- `GET /api/v1/history` reads only server-configured `logging.file` (`history.read_history`) — never accept a file path from query params. `history.py` scans backward in chunks, skips malformed lines, and LTTB-downsamples whole sample dicts so metric timestamps stay aligned.
- Shutdown: `cli.py` SIGTERM handler raises `KeyboardInterrupt` so main-thread `serve_forever()` unwinds into `finally` cleanup. Calling `server.shutdown()` from a main-thread signal handler deadlocks.
- BME280 forced mode: write `CTRL_HUM` before `CTRL_MEAS` on every cycle. I/O failures retry once after closing/reopening the bus handle, then raise `SensorError` (same for I2C and SPI).
- BME280 bus selection: `driver: "bme280"` handles both `interface: "i2c"` (default) and `interface: "spi"`. `bus` defaults to `1` for I2C and `0` for SPI. SPI-only keys `chip_select` (0–255, default 0), `max_speed_hz` (1–10_000_000, default 1_000_000), `spi_mode` (0 or 3 only, default 0) are rejected for I2C; `address` is rejected on SPI JSON `sensors` entries. SPI protocol: read via one `xfer2([reg | 0x80] + [0x00]*n)` returning `resp[1:]` (BME280 has NO post-command dummy byte, unlike BMP3xx); write via `xfer2([reg & 0x7F, val])`. On SPI `_open`, set `mode`/`max_speed_hz`/`bits_per_word=8`, do a dummy `CHIP_ID` read to switch from power-on I2C mode to SPI, then verify `CHIP_ID == 0x60`. `create_sensor` passes both `bus_factory` and `spi_factory`.
- `DataLogger.start()` records immediately in its background thread, then waits `interval_seconds`. Tests must expect that extra initial record (`record_once` itself is serialized by `_write_lock`).

## Config & deploy gotchas

- `calibration.enabled: false` disables offsets only; `altitude_m` still emits `pressure_sea_level_hpa`.
- Do not auto-load calibration JSON files implicitly. Flat calibration JSON works via `--calibration-file` or auto-detection in `--config`.
- Single-sensor CLI flags (`--driver`, `--bus`, `--address`, `--sensor-id`, `--interface`, `--chip-select`, `--max-speed-hz`, `--spi-mode`, `--pin`, `--gpio-chip`, offset flags) conflict with a config file defining `sensors` and raise `ValueError`. For the implicit default sensor (BME280 unless `--driver dht11 --pin ...`, which defaults `id` to `dht11` and `interface` to `gpio`), `--address` and SPI-only flags conflict with `gpio`, `pin` is required and `gpio_chip` defaults to `0`.
- Unknown keys in config sections are rejected (`_check_unknown_keys`), so adding config fields requires updating the allowed-key sets and validation in `config.py`. Sensor `id` must match `[A-Za-z0-9_-]+`. JSON `address` is rejected for every non-I2C interface (`spi` and `gpio`).
- Version lives in two places: `pyproject.toml` (`project.version`) and `sensor_nexus/__init__.py` (`__version__`); update both together.

## Deployment notes

- `deploy/install.sh` runs on the target Pi as root: apt-installs `python3-smbus2` if missing, also tries `python3-spidev` and `python3-libgpiod` (both warn without failing if unavailable so single-interface installs work), writes `/opt/sensor-nexus` (package plus READMEs and `docs/`) and `/etc/sensor-nexus/config.json` (never overwrites existing config), enables systemd unit but only starts it with `--start`, and never kills processes occupying the port.
- systemd unit defaults (`User=root`, `ProtectHome=true`) must be adjusted together for non-root runs: add `i2c` group/`SupplementaryGroups=i2c` for `/dev/i2c-*`, `spi` group/`spi` in `SupplementaryGroups` for `/dev/spidev*`, and/or `gpio` group/`gpio` in `SupplementaryGroups` for `/dev/gpiochip*`, and disable/adjust `ProtectHome` if `logging.file` is under `/home/...`. SPI also requires enabling SPI (`raspi-config` or `/boot/firmware/config.txt`) so `/dev/spidev*` exists; verify with `ls -l /dev/spidev*` (SPI cannot be probed with `i2cdetect`). GPIO does not need `raspi-config` or `dtoverlay=dht11` — in fact `dtoverlay=dht11` must NOT be loaded on the same pin because the kernel driver would claim it (`EBUSY`) and use a different decoding path.
- Check actual I2C wiring/address on the target (`i2cdetect -y 1`) rather than assuming defaults: BME280 modules may be strapped to `0x76` or `0x77`; probing an unpopulated address fails with `Errno 121 Remote I/O error`. During tests, avoid port conflicts with any existing service and write logs to temp paths.

## Docs

- Keep `README.md` (Chinese) and `README-en.md` (English) concise and aligned. Detailed documentation lives in `docs/` (Chinese) and `docs/en/` (English), with matching topic files in both trees; update both languages and their relative links together. User-level instructions require curly Chinese quotes “ ” in Chinese prose (straight `"..."` inside code/JSON snippets is fine).
