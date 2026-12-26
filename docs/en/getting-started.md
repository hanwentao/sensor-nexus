# Quick Start and CLI Examples

[Back to README](../../README-en.md) · Language: [中文](../getting-started.md) / English

Related: [Hardware](hardware.md) · [Configuration](configuration.md)

---

Run these commands from the repository root. No installation step is needed for development or manual runs — start with `python3 -m sensor_nexus` (Python 3.10 or newer required). To communicate with real hardware, install the matching Python library for BME280 I2C (`smbus2`), BME280 SPI (`spidev`), or DHT11 GPIO (`python3-libgpiod`). DS18B20 uses the kernel 1-Wire sysfs interface (`w1_therm`) and needs no Python hardware library, but `dtoverlay=w1-gpio` must be enabled with a reboot first (see [Hardware, wiring, and OS preparation](hardware.md)).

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

To run an implicit default DS18B20 over 1-Wire (assuming `dtoverlay=w1-gpio` is enabled in `/boot/firmware/config.txt` followed by a reboot; the ROM below is a format placeholder — replace it with a real directory name from `ls /sys/bus/w1/devices/`):

```bash
# With explicit ROM (required when multiple DS18B20s share the bus)
python3 -m sensor_nexus \
  --driver ds18b20 --rom 28-000000123456 \
  --host 0.0.0.0 --port 8000

# Omit --rom to auto-detect when exactly one DS18B20 is on the bus
python3 -m sensor_nexus --driver ds18b20 --host 0.0.0.0 --port 8000
```

Here the implicit sensor has `id: "ds18b20"`, `driver: "ds18b20"`, and `interface: "w1"` (`--interface w1` is also accepted explicitly); `bus`, `address`, `pin`, and `gpio_chip` must not be passed. DS18B20 emits only `temperature_c`, so only `--temp-offset` applies — non-zero `--pressure-offset`, non-zero `--humidity-offset`, and `--altitude` are rejected.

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
