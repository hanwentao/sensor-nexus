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

Manual deployment also requires `python3-smbus2` to be installed for the system Python in advance (plus `python3-spidev` and SPI enabled in `raspi-config` when using SPI, or `python3-libgpiod` when using DHT11 — no I2C/SPI or reboot needed for DHT11).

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

1. Add the target user to the group(s) for the interface(s) you use (`i2c` for I2C, `spi` for SPI, `gpio` for GPIO/DHT11) and verify `/dev/i2c-1`, `/dev/spidev0.0`, or `/dev/gpiochip0` (your configured device node) is accessible to that group:

   ```bash
   sudo usermod -aG i2c,spi,gpio <user>   # keep only the groups for interfaces you use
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

   - `SupplementaryGroups` ensures access to device nodes without requiring a login session: `i2c` for `/dev/i2c-*`, `spi` for `/dev/spidev*`, and `gpio` for `/dev/gpiochip*`. Keep only the group(s) for the interfaces you use.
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

- `Error: invalid configuration: ...` — invalid JSON syntax, unknown section keys, duplicate/invalid sensor IDs, out-of-range port or address, non-boolean flags, mixing I2C/SPI/GPIO-specific parameters (such as `address` on SPI/GPIO, `bus` on `gpio`, missing `pin` on DHT11, `spi_mode: 1`, or non-zero `pressure_offset` / non-null `altitude_m` on DHT11), or conflicting single-sensor CLI overrides with a `sensors` array.
- `Error: cannot start data logger: [Errno 13] Permission denied: ...` — the configured `logging.file` cannot be opened for append by the service user. Fix directory/file ownership or point `logging.file` to a directory writable by that user; `strict_startup: false` does not bypass this check.
- `Error: cannot bind HTTP server on ...: [Errno 98] Address already in use` — another process (for example an earlier service instance or a different web service) is already listening on that port. The installer intentionally does not kill processes on the port.
- `Warning: sensor '...' not readable at startup: ...` — with `strict_startup: false`, startup continues. For I2C check `i2cdetect -y <bus>` and `address`; for SPI check `ls -l /dev/spidev*`, `bus`, `chip_select`, wiring (MOSI/MISO/SCK/CSB), and `spi_mode`. In both cases confirm the module is a BME280 (chip ID `0x60`). For DHT11 check `ls -l /dev/gpiochip*`, `gpiodetect`, and `gpioinfo` for device nodes, permissions, and line ownership, and verify the BCM `pin` number, DATA/GND/VCC wiring, external pull-up, and `gpio_chip`.
- `cannot open SPI device /dev/spidev... (check that SPI is enabled and user has access)` — SPI is not enabled in `raspi-config` (so `/dev/spidev*` is absent), the `bus`/`chip_select` device node does not exist, or the service user lacks permission (add it to the `spi` group).
- `smbus2 is not installed; ...`, `spidev is not installed; ...`, or `gpiod (python3-libgpiod) is not installed; ...` — the Python module for that hardware is missing from the system Python. Install with `sudo apt install python3-smbus2`, `sudo apt install python3-spidev`, or `sudo apt install python3-libgpiod` respectively; in non-strict mode HTTP still starts (reads return `503`) and retries on later requests.
- `unexpected chip ID ... on SPI bus ... chip select ...` — the SPI line returned an ID other than `0x60` (for example `0x58` is BMP280). Common causes: breakout ties CSB permanently high (no SPI support), swapped/wrong MOSI or MISO wiring, CSB not connected or wrong `chip_select`, mismatched SPI mode/speed, or a BMP280 module instead of BME280.
- DHT11 `Device or resource busy` (`Errno 16`) — the GPIO line is already claimed by another process or kernel driver. Inspect consumers with `gpioinfo`. A frequent cause is `dtoverlay=dht11,gpiopin=...` in `/boot/firmware/config.txt` (or `/boot/config.txt`) which attaches the kernel IIO driver to that pin. This driver does not need that overlay: remove the `dtoverlay=dht11` line, reboot, and also make sure no other script or service is using the same GPIO.
- DHT11 `timed out waiting for response edges`, `checksum mismatch`, `ambiguous bit high pulse`, or `GPIO edge buffer overflow` — the driver already retries internally with minimum-interval pacing (4 attempts by default) and only raises `SensorError` (HTTP `503`) after all attempts fail. Occasional single retries that recover on their own are usually GPIO IRQ latency jitter under load; persistent failures point to wiring or pull-up issues: check that DATA is on the configured BCM pin (not physical pin number), that a 4.7 kΩ–10 kΩ pull-up to 3.3 V is present, that DATA is not pulled up to 5 V, that leads are short and solidly connected, and that power is stable.
