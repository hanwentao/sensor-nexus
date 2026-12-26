# AGENTS.md

## Privacy (never commit personal info)

Never write personal or machine-specific information into tracked files, docs, examples, tests, `AGENTS.md`, or commit messages:

- No real hostnames/machine names, usernames, personal home-directory paths, private/public IP addresses of user machines, credentials, or tokens.
- Do not record host-specific live deployment state (which machine runs which port/service, local drop-in configs) in repo files — describe only generic behavior.
- Do not copy real calibration offsets, site altitude, or live readings from real sensors into tests or docs; use generic synthetic values (e.g. `25.0` °C, `1013.25` hPa, `50.0` %RH, `altitude_m: 100.0`) and placeholder paths like `/tmp/...`.
- When inspecting or testing on real machines, keep their details in session context only; read-only inspect host files and never persist them into the repo or git history.

## Commands

Run from repo root (`tests/*` import `tests.fake_smbus` as a package):

- Full test suite: `python3 -m unittest discover -v` (takes ~5s due to subprocess and timeout tests; no `smbus2` or hardware needed).
- Single module: `python3 -m unittest tests.test_bme280 -v`
- Single test: `python3 -m unittest tests.test_bme280.BME280DriverTests.test_chip_id_mismatch_raises_and_closes_bus`
- Run service without installing: `python3 -m sensor_nexus --help` or `python3 -m sensor_nexus --host 127.0.0.1 --port 0`.
- No pytest, linter, formatter, typechecker, Makefile, or CI workflows are configured; do not invent lint/test commands.

## Architecture & code invariants

- Target Raspberry Pi OS hosts use system Python + apt `python3-smbus2` (no pip/venv assumed). Keep runtime `dependencies` stdlib-only. Keep `smbus2` import lazy inside `_default_bus_factory` (or injected via `bus_factory`); a top-level `import smbus2` breaks tests on hosts without `smbus2`.
- Circular-import trap: `sensor_nexus/config.py` imports `DRIVERS` from `sensor_nexus.sensors` at runtime. Modules under `sensor_nexus/sensors/` must import `SensorConfig` only under `if TYPE_CHECKING:`.
- New drivers: subclass `Sensor` (`_read_values`, `_describe_hardware`, optional `close`) and register in `sensors/__init__.py` `DRIVERS` (`SensorConfig` validates `driver in DRIVERS`). Both `_read_values` and `_describe_hardware` run under `self._lock`, so `_describe_hardware` must not perform I/O.
- Result shape: `Calibration.apply()` returns physical value keys only (no `timestamp`); `Sensor.read()` wraps them in `{sensor, driver, timestamp, values}`.
- Web dashboard is served at root `/` (`GET` also serves `/style.css`, `/app.js`). `/api/v1/ui` does not exist (404). Other unmatched GET paths (`/unknown`, `/non-api-path`, `/api/v2/readings`, etc.) also return 404 by design, and `POST`/`PUT`/`DELETE`/`PATCH` return 405.
- `http_server.py` uses HTTP/1.1 keep-alive: always send responses via `_send_json` or `_send_bytes` (both set `Content-Length`) or clients will hang.
- Web frontend (`sensor_nexus/web/`) must stay offline-friendly vanilla HTML/CSS/JS with zero external/CDN URLs and no inline `<script>`/`style=` in HTML (strict CSP). Package data is declared in `pyproject.toml` (`[tool.setuptools.package-data]`) and copied by `deploy/install.sh`. All `data-i18n` keys must exist in both `zh` and `en` (`tests/test_web_ui.py` checks parity).
- `GET /api/v1/history` reads only server-configured `logging.file` (`history.read_history`) — never accept a file path from query params. `history.py` scans backward in chunks, skips malformed lines, and LTTB-downsamples whole sample dicts so metric timestamps stay aligned.
- Shutdown: `cli.py` SIGTERM handler raises `KeyboardInterrupt` so main-thread `serve_forever()` unwinds into `finally` cleanup. Calling `server.shutdown()` from a main-thread signal handler deadlocks.
- BME280 forced mode: write `CTRL_HUM` before `CTRL_MEAS` on every cycle. I/O failures retry once after closing/reopening the bus, then raise `SensorError`.
- `DataLogger.start()` records immediately in its background thread, then waits `interval_seconds`. Tests must expect that extra initial record (`record_once` itself is serialized by `_write_lock`).

## Config & deploy gotchas

- `calibration.enabled: false` disables offsets only; `altitude_m` still emits `pressure_sea_level_hpa`.
- Do not auto-load calibration JSON files implicitly. Flat calibration JSON works via `--calibration-file` or auto-detection in `--config`.
- Single-sensor CLI flags (`--bus`, `--address`, `--sensor-id`, offset flags) conflict with a config file defining `sensors` and raise `ValueError`.
- Unknown keys in config sections are rejected (`_check_unknown_keys`), so adding config fields requires updating the allowed-key sets and validation in `config.py`. Sensor `id` must match `[A-Za-z0-9_-]+`.
- Version lives in two places: `pyproject.toml` (`project.version`) and `sensor_nexus/__init__.py` (`__version__`); update both together.

## Deployment notes

- `deploy/install.sh` runs on the target Pi as root: apt-installs `python3-smbus2` if missing, writes `/opt/sensor-nexus` and `/etc/sensor-nexus/config.json` (never overwrites existing config), enables systemd unit but only starts it with `--start`, and never kills processes occupying the port.
- systemd unit defaults (`User=root`, `ProtectHome=true`) must be adjusted together for non-root runs: add `i2c` group/`SupplementaryGroups=i2c`, and disable/adjust `ProtectHome` if `logging.file` is under `/home/...`.
- Check actual I2C wiring/address on the target (`i2cdetect -y 1`) rather than assuming defaults: BME280 modules may be strapped to `0x76` or `0x77`; probing an unpopulated address fails with `Errno 121 Remote I/O error`. During tests, avoid port conflicts with any existing service and write logs to temp paths.

## Docs

- `README.md` is in Chinese. User-level instructions require curly Chinese quotes “ ” in Chinese prose (straight `"..."` inside code/JSON snippets is fine).
