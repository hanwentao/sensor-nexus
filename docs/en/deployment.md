# Deployment and Troubleshooting

[Back to README](../../README-en.md) · Language: [中文](../deployment.md) / English

Related: [Hardware](hardware.md) · [Configuration](configuration.md)

---

These commands are run on the target Raspberry Pi. Deployment never automatically stops or replaces unrelated processes occupying the HTTP port.

## Option 1: Use the installation script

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
2. Installs `sensor_nexus/` into `/opt/sensor-nexus/` (replacing `/opt/sensor-nexus/sensor_nexus` and removing `__pycache__` directories) and, when present in the source tree, also copies `README.md`, `README-en.md`, and `docs/` there (replacing any previous `/opt/sensor-nexus/docs` copy) for offline documentation.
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

## Option 2: Manual deployment

```bash
sudo mkdir -p /opt/sensor-nexus /etc/sensor-nexus
sudo cp -r sensor_nexus README.md README-en.md docs /opt/sensor-nexus/
# First deployment only; omit the next line if you already have a tuned config:
sudo cp config.example.json /etc/sensor-nexus/config.json
sudoedit /etc/sensor-nexus/config.json
sudo cp deploy/sensor-nexus.service /etc/systemd/system/sensor-nexus.service
sudo systemctl daemon-reload
sudo systemctl enable --now sensor-nexus
```

Manual deployment also requires `python3-smbus2` to be installed for the system Python in advance (plus `python3-spidev` and SPI enabled in `raspi-config` when using SPI, or `python3-libgpiod` when using DHT11 — no I2C/SPI or reboot needed for DHT11). DS18B20 needs no extra Python package, but requires `dtoverlay=w1-gpio` in `/boot/firmware/config.txt` (or `/boot/config.txt`) followed by a Raspberry Pi reboot.

## Default systemd unit behavior

`deploy/sensor-nexus.service` sets:

- `WorkingDirectory=/opt/sensor-nexus`
- `ExecStart=/usr/bin/python3 -m sensor_nexus --config /etc/sensor-nexus/config.json`
- `User=root`, `Group=root`
- `Restart=always`, `RestartSec=5`
- Hardening options `NoNewPrivileges=true`, `PrivateTmp=true`, and `ProtectHome=true`

Because `Restart=always` restarts on clean or unclean exits and `RestartSec=5` waits five seconds between attempts, any persistent startup error (bad permissions, port conflict, invalid config, or `strict_startup: true` sensor failure) shows up in `systemctl status` as `activating (auto-restart)` with `Result: exit-code`.

## Running as a non-root user

Running as `root` avoids extra permission setup, but an unprivileged service account/user is also supported. Using a systemd drop-in avoids having your overrides overwritten when `install.sh` re-copies the unit file:

1. Add the target user to the group(s) for the interface(s) you use (`i2c` for I2C, `spi` for SPI, `gpio` for GPIO/DHT11) and verify `/dev/i2c-1`, `/dev/spidev0.0`, or `/dev/gpiochip0` (your configured device node) is accessible to that group. **DS18B20 needs no supplementary group:** the `/sys/bus/w1/devices/28-*/w1_slave` sysfs files it reads are mode `0444` (world-readable) by default:

   ```bash
   sudo usermod -aG i2c,spi,gpio <user>   # keep only the groups for interfaces you use; skip entirely for DS18B20-only setups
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

   - `SupplementaryGroups` ensures access to device nodes without requiring a login session: `i2c` for `/dev/i2c-*`, `spi` for `/dev/spidev*`, and `gpio` for `/dev/gpiochip*`. Keep only the group(s) for the interfaces you use. DS18B20 (`w1`) reads `w1_slave` under `/sys/bus/w1/devices`, which is world-readable (`0444`) by default and unaffected by `ProtectHome=true` or `PrivateTmp=true`, so a DS18B20-only deployment can omit the `SupplementaryGroups` line entirely.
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

## Troubleshooting

If systemd keeps restarting the service, inspect logs first:

```bash
journalctl -u sensor-nexus.service -n 100 --no-pager
systemctl status sensor-nexus.service --no-pager -l
```

Common startup errors and causes:

- `Error: invalid configuration: ...` — invalid JSON syntax, unknown section keys, duplicate/invalid sensor IDs, out-of-range port or address, non-boolean flags, mixing interface-specific parameters (such as `address` on SPI/GPIO/W1, `bus` on `gpio`/`w1`, missing `pin` on DHT11, `spi_mode: 1`, non-zero `pressure_offset` or non-null `altitude_m` on DHT11, `rom` on a non-`w1` interface or a malformed/non-`28` `rom`, or non-zero `pressure_offset`/`humidity_offset` or non-null `altitude_m` on DS18B20), or conflicting single-sensor CLI overrides (including `--rom`) with a `sensors` array.
- `Error: cannot start data logger: [Errno 13] Permission denied: ...` — the configured `logging.file` cannot be opened for append by the service user. Fix directory/file ownership or point `logging.file` to a directory writable by that user; `strict_startup: false` does not bypass this check.
- `Error: cannot bind HTTP server on ...: [Errno 98] Address already in use` — another process (for example an earlier service instance or a different web service) is already listening on that port. The installer intentionally does not kill processes on the port.
- `Warning: sensor '...' not readable at startup: ...` — with `strict_startup: false`, startup continues. For I2C check `i2cdetect -y <bus>` and `address`; for SPI check `ls -l /dev/spidev*`, `bus`, `chip_select`, wiring (MOSI/MISO/SCK/CSB), and `spi_mode`. In both cases confirm the module is a BME280 (chip ID `0x60`). For DHT11 check `ls -l /dev/gpiochip*`, `gpiodetect`, and `gpioinfo` for device nodes, permissions, and line ownership, and verify the BCM `pin` number, DATA/GND/VCC wiring, external pull-up, and `gpio_chip`. For DS18B20 run `ls -l /sys/bus/w1/devices/` to check whether the expected `28-xxxxxxxxxxxx` directory exists and that `rom` matches it exactly, and verify `dtoverlay=w1-gpio` is in the boot config and the Pi has been rebooted, DQ is wired to the overlay's GPIO (BCM GPIO4 / Pin 7 by default), a 4.7 kΩ pull-up connects DQ to 3.3 V, and VDD is wired to 3.3 V.
- `cannot open SPI device /dev/spidev... (check that SPI is enabled and user has access)` — SPI is not enabled in `raspi-config` (so `/dev/spidev*` is absent), the `bus`/`chip_select` device node does not exist, or the service user lacks permission (add it to the `spi` group).
- `smbus2 is not installed; ...`, `spidev is not installed; ...`, or `gpiod (python3-libgpiod) is not installed; ...` — the Python module for that hardware is missing from the system Python. Install with `sudo apt install python3-smbus2`, `sudo apt install python3-spidev`, or `sudo apt install python3-libgpiod` respectively; in non-strict mode HTTP still starts (reads return `503`) and retries on later requests.
- `unexpected chip ID ... on SPI bus ... chip select ...` — the SPI line returned an ID other than `0x60` (for example `0x58` is BMP280). Common causes: breakout ties CSB permanently high (no SPI support), swapped/wrong MOSI or MISO wiring, CSB not connected or wrong `chip_select`, mismatched SPI mode/speed, or a BMP280 module instead of BME280.
- DHT11 `Device or resource busy` (`Errno 16`) — the GPIO line is already claimed by another process or kernel driver. Inspect consumers with `gpioinfo`. A frequent cause is `dtoverlay=dht11,gpiopin=...` in `/boot/firmware/config.txt` (or `/boot/config.txt`) which attaches the kernel IIO driver to that pin. This driver does not need that overlay: remove the `dtoverlay=dht11` line, reboot, and also make sure no other script or service is using the same GPIO.
- DHT11 `timed out waiting for response edges`, `checksum mismatch`, `ambiguous bit high pulse`, or `GPIO edge buffer overflow` — the driver already retries internally with minimum-interval pacing (4 attempts by default) and only raises `SensorError` (HTTP `503`) after all attempts fail. Occasional single retries that recover on their own are usually GPIO IRQ latency jitter under load; persistent failures point to wiring or pull-up issues: check that DATA is on the configured BCM pin (not physical pin number), that a 4.7 kΩ–10 kΩ pull-up to 3.3 V is present, that DATA is not pulled up to 5 V, that leads are short and solidly connected, and that power is stable.
- DS18B20 `cannot list 1-Wire sysfs directory /sys/bus/w1/devices` or `no DS18B20 (28-*) devices found` — the 1-Wire kernel driver is not active or no DS18B20 was enumerated on the bus. The usual causes are a missing `dtoverlay=w1-gpio` line in `/boot/firmware/config.txt` (or `/boot/config.txt`), editing it without rebooting, or placing the line under a conditional `[pi...]` section that filters it out. Check `grep -n w1 /boot/firmware/config.txt`, `ls /sys/bus/w1/devices/`, and `dmesg | grep -i -E 'w1|onewire'`. If `/sys/bus/w1/devices/` exists but has no `28-*` subdirectory, check sensor power (VDD on 3.3 V, common GND), that DQ is wired to the overlay's BCM pin (GPIO4 / Pin 7 by default, or your `gpiopin=` choice), that the 4.7 kΩ pull-up connects DQ to 3.3 V, and that the pin is not claimed by DHT11, `dtoverlay=dht11`, or another process.
- DS18B20 `multiple DS18B20 devices found on 1-Wire bus ...` — several `28-*` devices were found while `rom` was omitted, so the driver cannot tell which one to read. Set a distinct `"rom"` on each DS18B20 entry in `sensors` (use a directory name from the error message or from `ls /sys/bus/w1/devices/`).
- DS18B20 `configured DS18B20 ROM '...' not found under ...` — the configured `rom` is not currently on the bus. The error message also lists currently available ROMs (`available DS18B20 devices: ...`); compare them to catch a mistyped serial number or swapped probes, or check that sensor's power and contact for dropouts. The kernel normally re-enumerates automatically after reconnecting a probe; if a sensor never reappears, reboot the Pi to trigger a fresh 1-Wire bus search.
- DS18B20 `w1_slave reports CRC failure`, `DS18B20 scratchpad CRC8 mismatch`, `temperature out of range`, or `power-on reset temperature 85.0 C` — the driver already retries internally every `0.2` s (3 attempts by default) and raises `SensorError` (HTTP `503`) only when all attempts fail. Occasional recovered retries usually come from bus noise or loose contacts; persistent failures point to wiring, pull-up, or power problems: check that the 4.7 kΩ pull-up to 3.3 V is present and not overloaded (only **one** 4.7 kΩ resistor for the whole bus — multiple parallel pull-ups or too-large resistance both distort waveforms), that DQ is never pulled up to 5 V, that you are not using parasite power that browns out during conversion (the classic symptom is reading the power-on default `85.0` °C — wire 3.3 V to VDD to fix it), that leads are not excessively long (for long runs use twisted pairs and keep them away from mains wiring), and that the same GPIO is not shared with DHT11 or another 1-Wire-like peripheral.
