# Quick Start and CLI Examples

[Back to README](../../README-en.md) · Language: [中文](../getting-started.md) / English

Related: [Hardware](hardware.md) · [Configuration](configuration.md)

---

Run these commands from the repository root. No installation step is needed for development or manual runs — start with `python3 -m sensor_nexus` (Python 3.10 or newer required), but the matching hardware library (`smbus2` for BME280 I2C, `spidev` for BME280 SPI, `python3-libgpiod` for DHT11 GPIO) must be installed to communicate with real hardware.

## 1. Run with defaults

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

## 2. Override parameters from the CLI or import a flat calibration file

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

## 3. Run with a JSON configuration file

```bash
cp config.example.json config.json
# Edit config.json (ignored by .gitignore), then:
python3 -m sensor_nexus --config config.json
```

A JSON configuration file is recommended for multi-sensor setups or systemd deployments.
