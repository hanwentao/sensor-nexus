"""Command-line entry point for Sensor Nexus."""

from __future__ import annotations

import argparse
import json
import signal
import sys

from . import __version__
from .config import AppConfig, load_config, parse_address
from .datalogger import DataLogger
from .http_server import SensorNexusHTTPServer
from .sensors import DRIVERS, create_sensor
from .sensors.base import Sensor


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sensor-nexus",
        description="Serve sensor readings as JSON over a REST HTTP API.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", default=None, help="path to JSON configuration file")
    parser.add_argument(
        "--host", default=None, help="bind address (default: 0.0.0.0, or server.host in config)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="TCP port (default: 8000, or server.port in config)",
    )
    parser.add_argument(
        "--strict-startup",
        action="store_true",
        help="exit with an error at startup if any configured sensor cannot be read",
    )
    parser.add_argument(
        "--driver",
        choices=sorted(DRIVERS),
        default=None,
        help="driver for implicit default sensor (default: bme280; not for use with 'sensors' config)",
    )
    parser.add_argument(
        "--sensor-id",
        default=None,
        help="id of the implicit default sensor (default: driver name; not for use with 'sensors' config)",
    )
    parser.add_argument(
        "--bus",
        type=int,
        default=None,
        help="bus number for implicit default sensor (I2C bus or SPI bus; default: 1 for I2C, 0 for SPI)",
    )
    parser.add_argument(
        "--address",
        type=parse_address,
        default=None,
        help="I2C address for implicit default sensor, decimal or hex (default: 0x77; I2C only)",
    )
    parser.add_argument(
        "--interface",
        choices=("i2c", "spi", "gpio", "w1"),
        default=None,
        help="interface for implicit default sensor (default: i2c for bme280, gpio for dht11, w1 for ds18b20)",
    )
    parser.add_argument(
        "--pin",
        type=int,
        default=None,
        help="BCM GPIO line offset (pin number on gpiochip) for DHT11 (required with --driver dht11)",
    )
    parser.add_argument(
        "--gpio-chip",
        type=int,
        default=None,
        help="gpiochip index for DHT11, 0 means /dev/gpiochip0 (default: 0)",
    )
    parser.add_argument(
        "--rom",
        default=None,
        help="1-Wire ROM ID for DS18B20 (e.g. 28-000000123456; optional if exactly one DS18B20 is on the bus)",
    )
    parser.add_argument(
        "--chip-select",
        type=int,
        default=None,
        help="SPI chip-select number for implicit default sensor (default: 0; /dev/spidev<bus>.<chip_select>)",
    )
    parser.add_argument(
        "--max-speed-hz",
        type=int,
        default=None,
        help="SPI clock speed in Hz for implicit default sensor (default: 1000000, max 10000000)",
    )
    parser.add_argument(
        "--spi-mode",
        type=int,
        default=None,
        help="SPI mode for implicit default sensor: 0 (default) or 3",
    )
    parser.add_argument(
        "--calibration-file",
        default=None,
        help="flat JSON calibration file for the implicit default sensor",
    )
    parser.add_argument("--temp-offset", type=float, default=None, help="temperature offset in deg C")
    parser.add_argument("--pressure-offset", type=float, default=None, help="station pressure offset in hPa")
    parser.add_argument(
        "--humidity-offset",
        type=float,
        default=None,
        help="humidity offset in %% RH (applied after temperature compensation)",
    )
    parser.add_argument(
        "--altitude",
        type=float,
        default=None,
        help="site altitude in meters; adds pressure_sea_level_hpa to values",
    )
    parser.add_argument(
        "--no-rh-temp-comp",
        action="store_true",
        help="disable vapor-pressure based RH compensation when temp offset is non-zero",
    )
    parser.add_argument(
        "--no-calibration",
        action="store_true",
        help="disable calibration offsets (altitude conversion still applies if altitude_m is set)",
    )
    parser.add_argument(
        "--log-file",
        default=None,
        help="append JSONL records to this file (off if unset)",
    )
    parser.add_argument(
        "--log-interval",
        type=float,
        default=None,
        help="seconds between JSONL records (default: 300)",
    )
    return parser


def _app_config_from_args(args: argparse.Namespace) -> AppConfig:
    try:
        return load_config(
            config_path=args.config,
            calibration_file=args.calibration_file,
            host=args.host,
            port=args.port,
            strict_startup=args.strict_startup,
            driver=args.driver,
            sensor_id=args.sensor_id,
            bus=args.bus,
            address=args.address,
            interface=args.interface,
            chip_select=args.chip_select,
            max_speed_hz=args.max_speed_hz,
            spi_mode=args.spi_mode,
            pin=args.pin,
            gpio_chip=args.gpio_chip,
            rom=args.rom,
            temp_offset=args.temp_offset,
            pressure_offset=args.pressure_offset,
            humidity_offset=args.humidity_offset,
            altitude=args.altitude,
            no_rh_temp_comp=args.no_rh_temp_comp,
            no_calibration=args.no_calibration,
            log_file=args.log_file,
            log_interval=args.log_interval,
        )
    except Exception as exc:
        raise SystemExit(f"Error: invalid configuration: {exc}") from exc


def main() -> None:
    args = build_parser().parse_args()
    app_cfg = _app_config_from_args(args)

    sensors: list[Sensor] = []
    try:
        for sensor_cfg in app_cfg.sensors:
            sensors.append(create_sensor(sensor_cfg))
    except Exception as exc:
        for s in sensors:
            s.close()
        raise SystemExit(f"Error: cannot create sensors: {exc}") from exc

    if app_cfg.server.strict_startup:
        try:
            for sensor in sensors:
                sensor.read()
        except Exception as exc:
            for s in sensors:
                s.close()
            raise SystemExit(f"Error: sensor startup check failed: {exc}") from exc
    else:
        # Warm up connectivity status without refusing to start HTTP.
        for sensor in sensors:
            try:
                sensor.read()
            except Exception as exc:
                print(
                    f"Warning: sensor '{sensor.id}' not readable at startup: {exc}",
                    file=sys.stderr,
                    flush=True,
                )

    try:
        server = SensorNexusHTTPServer(
            (app_cfg.server.host, app_cfg.server.port),
            sensors,
            log_file=app_cfg.logging.file,
            log_interval=app_cfg.logging.interval_seconds,
        )
    except OSError as exc:
        for s in sensors:
            s.close()
        raise SystemExit(
            f"Error: cannot bind HTTP server on {app_cfg.server.host}:{app_cfg.server.port}: {exc}"
        ) from exc

    logger: DataLogger | None = None
    if app_cfg.logging.file is not None:
        logger = DataLogger(
            sensors,
            app_cfg.logging.file,
            app_cfg.logging.interval_seconds,
        )
        try:
            logger.start()
        except Exception as exc:
            server.server_close()
            for s in sensors:
                s.close()
            raise SystemExit(f"Error: cannot start data logger: {exc}") from exc

    def _handle_sigterm(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _handle_sigterm)

    bound_host, bound_port = server.server_address[:2]
    print(
        f"Sensor Nexus {__version__} listening on http://{bound_host}:{bound_port} - "
        f"sensors: {json.dumps([s.describe() for s in sensors], ensure_ascii=False)} - "
        f"data logging: "
        + (
            f"{logger.file_path} every {logger.interval_seconds}s ({len(logger.sensors)} sensors)"
            if logger is not None
            else "disabled"
        ),
        file=sys.stderr,
        flush=True,
    )
    print(
        f"Web UI: http://{bound_host}:{bound_port}/",
        file=sys.stderr,
        flush=True,
    )
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nShutting down...", file=sys.stderr, flush=True)
    finally:
        if logger is not None:
            logger.stop()
        server.server_close()
        for s in sensors:
            s.close()


if __name__ == "__main__":
    main()
