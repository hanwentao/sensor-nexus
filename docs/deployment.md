# 部署与故障排查

[返回 README](../README.md) · 语言：中文 / [English](en/deployment.md)

相关文档：[硬件接线与系统准备](hardware.md) · [配置说明](configuration.md)

---

以下命令在目标树莓派上执行。部署过程绝不会自动停止或替换占用 HTTP 端口的无关进程。

## 方式一：使用安装脚本

先把项目拷贝到树莓派（例如从工作站执行，将 `<user>` 和 `<pi-host>` 替换为目标用户名和主机地址）：

```bash
rsync -av --exclude '__pycache__' ./ <user>@<pi-host>:~/sensor-nexus/
```

然后在树莓派上执行：

```bash
cd ~/sensor-nexus
sudo ./deploy/install.sh
# 或者在检查配置后一步完成安装并立即启动/重启服务：
sudo ./deploy/install.sh --start
```

`install.sh` 必须以 root 身份运行，行为如下：

1. 检查 `python3` 存在且 `import smbus2` 成功；如果缺少 `smbus2`，执行 `apt-get update` 并安装 `python3-smbus2`。同样检查 `spidev`（SPI 用）与 `gpiod`（DHT11 GPIO 用），若缺失则用 apt 尝试安装 `python3-spidev` / `python3-libgpiod`；若这两个可选包安装失败只打印警告、不中断安装，方便纯 I2C 或纯 GPIO 环境部署（用户也可之后手动 `sudo apt install python3-spidev` 或 `sudo apt install python3-libgpiod`）。
2. 将 `sensor_nexus/` 安装到 `/opt/sensor-nexus/`（替换 `/opt/sensor-nexus/sensor_nexus` 并清理 `__pycache__` 目录）；如果源码中存在 `README.md`、`README-en.md` 和 `docs/`，也一并复制到 `/opt/sensor-nexus/`（其中 `docs/` 会先清理旧副本再替换），方便离线查阅文档。
3. **仅当** `/etc/sensor-nexus/config.json` 不存在时，才从 `config.example.json` 创建它。安装脚本绝不会覆盖或修改已有配置文件。
4. 将 `deploy/sensor-nexus.service` 复制到 `/etc/systemd/system/sensor-nexus.service`（覆盖该单元文件），执行 `systemctl daemon-reload`，并 `enable` 该服务使其开机自启。`/etc/systemd/system/sensor-nexus.service.d/` 下的 drop-in 覆盖配置会原样保留。
5. 使用 `ss` 检查配置的 TCP 端口是否已在监听，如果是则打印警告，但不会杀掉或停止占用端口的进程。
6. 不带 `--start` 时，把启动或重启服务留给你决定。如果代码是在服务已在运行时覆盖安装的，需要执行 `sudo systemctl restart sensor-nexus`（或传入 `--start`）才能让运行中的进程加载新代码。

确认配置无误且配置的 TCP 端口空闲后，启动并查看状态：

```bash
sudo systemctl start sensor-nexus
systemctl status sensor-nexus --no-pager -l
journalctl -u sensor-nexus -f
```

在另一个终端验证接口（如果配置了其他端口，请把 `8000` 替换掉）：

```bash
curl -s http://127.0.0.1:8000/api/v1/health
curl -s http://127.0.0.1:8000/api/v1/sensors
curl -s http://127.0.0.1:8000/api/v1/sensors/bme280
```

## 方式二：手动部署

```bash
sudo mkdir -p /opt/sensor-nexus /etc/sensor-nexus
sudo cp -r sensor_nexus README.md README-en.md docs /opt/sensor-nexus/
# 仅首次部署执行；已有调好的配置时请省略下一行：
sudo cp config.example.json /etc/sensor-nexus/config.json
sudoedit /etc/sensor-nexus/config.json
sudo cp deploy/sensor-nexus.service /etc/systemd/system/sensor-nexus.service
sudo systemctl daemon-reload
sudo systemctl enable --now sensor-nexus
```

手动部署同样需要先在系统 Python 环境中安装好 `python3-smbus2`（使用 SPI 时还需安装 `python3-spidev` 并在 `raspi-config` 中开启 SPI；使用 DHT11 时还需安装 `python3-libgpiod`，无需开启 I2C/SPI；使用 DS18B20 时无需安装额外 Python 库，但必须在 `/boot/firmware/config.txt` 或 `/boot/config.txt` 中配置 `dtoverlay=w1-gpio` 并重启树莓派）。

## 默认 systemd 单元行为

`deploy/sensor-nexus.service` 设置了：

- `WorkingDirectory=/opt/sensor-nexus`
- `ExecStart=/usr/bin/python3 -m sensor_nexus --config /etc/sensor-nexus/config.json`
- `User=root`、`Group=root`
- `Restart=always`、`RestartSec=5`
- 安全加固选项 `NoNewPrivileges=true`、`PrivateTmp=true` 和 `ProtectHome=true`

由于 `Restart=always` 在干净或非干净退出后都会重启服务，而 `RestartSec=5` 每次等待 5 秒，任何持续存在的启动错误（权限不足、端口冲突、配置非法或 `strict_startup: true` 下传感器读取失败）都会在 `systemctl status` 中显示为 `activating (auto-restart)`，且 `Result: exit-code`。

## 以非 root 用户运行

以 `root` 运行可以省去额外的权限配置，但也支持使用普通用户或专用服务账号运行。推荐使用 systemd drop-in，避免 `install.sh` 重新复制单元文件时覆盖你的改动：

1. 把目标用户加入所需接口的组（I2C 用 `i2c` 组，SPI 用 `spi` 组，GPIO/DHT11 用 `gpio` 组），并确认 `/dev/i2c-1`、`/dev/spidev0.0` 或 `/dev/gpiochip0`（你实际配置的设备节点）对相应组可访问。**DS18B20 不需要任何附加组**：它读取的 `/sys/bus/w1/devices/28-*/w1_slave` 默认是 `0444`（所有用户可读）：

   ```bash
   sudo usermod -aG i2c,spi,gpio <user>   # 只用部分接口时只保留对应组；纯 DS18B20 无需执行
   ls -l /dev/i2c-* /dev/spidev* /dev/gpiochip*
   ```

2. 使用 `sudo systemctl edit sensor-nexus.service` 创建 drop-in：

   ```ini
   [Service]
   User=<user>
   Group=<user>
   SupplementaryGroups=i2c spi gpio
   ProtectHome=false
   ```

   - `SupplementaryGroups` 确保服务无需交互式登录会话也能访问设备节点：`i2c` 对应 `/dev/i2c-*`，`spi` 对应 `/dev/spidev*`，`gpio` 对应 `/dev/gpiochip*`；只用其中一种或两种接口时只保留对应组即可。DS18B20（`w1`）读取的 `/sys/bus/w1/devices` 下 `w1_slave` 默认对所有用户开放读权限（`0444`），不受 `ProtectHome=true` 或 `PrivateTmp=true` 影响，因此纯 DS18B20 服务可删掉 `SupplementaryGroups` 整行。
   - 如果 `logging.file` 位于 `/home/...` 下，必须把 `ProtectHome` 设为 `false`；使用默认的 `ProtectHome=true` 时，即使文件系统权限看起来正确，systemd 也会让服务无法访问家目录。

3. 如果 `logging.file` 放在 `/var/log` 下，请使用归属服务用户的专用子目录，而不是直接放在 root 所有的 `/var/log` 根目录中（以下示例使用 `<user>`）：

   ```bash
   sudo install -d -o <user> -g <user> -m 0755 /var/log/sensor-nexus
   ```

   然后在 `/etc/sensor-nexus/config.json` 中设置 `"logging": {"file": "/var/log/sensor-nexus/data.jsonl", "interval_seconds": 300}`。同时确保该路径下已有的日志文件也归 `<user>` 所有或对其可写。

4. 重新加载 systemd 并重启服务，然后检查健康状态与读数：

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl restart sensor-nexus.service
   systemctl status sensor-nexus.service --no-pager -l
   journalctl -u sensor-nexus.service -n 50 --no-pager
   ```

## 故障排查

如果 systemd 反复重启服务，先查看日志：

```bash
journalctl -u sensor-nexus.service -n 100 --no-pager
systemctl status sensor-nexus.service --no-pager -l
```

常见启动报错及原因：

- `Error: invalid configuration: ...` —— JSON 语法错误、配置节含未知键、传感器 `id` 重复或非法、端口或地址越界、布尔字段类型不对、接口专属参数混用（如 SPI 下写 `address` 或 `spi_mode: 1`、`gpio` 下写 `bus`、漏写 `pin`、DHT11 配置非零 `pressure_offset` 或 `altitude_m`、`w1` 下写 `bus`/`address`/`pin`、在非 `w1` 接口写 `rom` 或 `rom` 不是合法的 `28-` 家族格式、DS18B20 配置非零 `pressure_offset`/`humidity_offset` 或非空 `altitude_m`），或单传感器 CLI 覆盖参数（含 `--rom`）与 `sensors` 数组冲突。
- `Error: cannot start data logger: [Errno 13] Permission denied: ...` —— 运行服务的用户无权以追加模式打开配置的 `logging.file`。请修正文件/目录属主与权限，或把 `logging.file` 改到该用户可写的目录；`strict_startup: false` 不会跳过此检查。
- `Error: cannot bind HTTP server on ...: [Errno 98] Address already in use` —— 另一个进程（例如旧的服务实例或其他 Web 服务）已在监听该端口。安装脚本故意不会杀掉占用端口的进程。
- `Warning: sensor '...' not readable at startup: ...` —— 在 `strict_startup: false` 下启动仍会继续。I2C 请用 `i2cdetect -y <bus>` 检查总线并确认 `address` 与实际一致；SPI 请用 `ls -l /dev/spidev*` 确认设备节点存在，并核对 `bus`、`chip_select`、接线（MOSI/MISO/SCK/CSB）与 `spi_mode`，两种情况都要确认模块是 BME280（芯片 ID `0x60`）。DHT11 请用 `ls -l /dev/gpiochip*`、`gpiodetect`、`gpioinfo` 检查设备节点、权限与引脚占用，并核对 BCM `pin` 编号、DATA/GND/VCC 接线、外部上拉和 `gpio_chip` 是否选对。DS18B20 请用 `ls -l /sys/bus/w1/devices/` 查看是否出现对应的 `28-xxxxxxxxxxxx` 目录并核对配置中的 `rom` 是否拼写一致，同时检查 `dtoverlay=w1-gpio` 是否已写入启动配置并重启过、DATA（DQ）接线是否在 overlay 指定的引脚上（默认 GPIO4 / Pin 7）、是否有 4.7kΩ 上拉到 3.3V 以及 VDD 是否接在 3.3V。
- `cannot open SPI device /dev/spidev... (check that SPI is enabled and user has access)` —— SPI 未在 `raspi-config` 中启用（导致 `/dev/spidev*` 不存在）、`bus`/`chip_select` 对应的设备节点不存在，或当前用户没有访问权限（需加入 `spi` 组，见[非 root 运行权限](hardware.md#非-root-运行权限)）。
- `smbus2 is not installed; ...`、`spidev is not installed; ...` 或 `gpiod (python3-libgpiod) is not installed; ...` —— 系统 Python 环境缺少对应硬件库。分别用 `sudo apt install python3-smbus2`、`sudo apt install python3-spidev` 或 `sudo apt install python3-libgpiod` 安装；非严格启动下进程仍会启动 HTTP，但读数接口返回 `503`，补齐依赖后下一次请求会自动重连重试。
- `unexpected chip ID ... on SPI bus ... chip select ...` —— SPI 线上读到的芯片 ID 不是 `0x60`（例如 `0x58` 是 BMP280）。常见原因：模块在板上把 CSB 拉死不支持 SPI、MOSI/MISO 接反或接错针脚、CSB 没接或 `chip_select` 与实际片选不符、SPI 模式/速率不匹配，或把 BMP280 误当 BME280 使用。
- DHT11 报 `Device or resource busy`（`Errno 16`）—— 对应 GPIO 已被其他进程或内核驱动占用。用 `gpioinfo` 查看线路 consumer；最常见原因是在 `/boot/firmware/config.txt`（或 `/boot/config.txt`）中配置过 `dtoverlay=dht11,gpiopin=...` 让内核 IIO 驱动占用了同一引脚。本驱动不需要该 overlay，请移除对应 `dtoverlay=dht11` 行并重启后再启动本服务；也要确认没有其他脚本或服务在同时使用同一 GPIO。
- DHT11 报 `timed out waiting for response edges`、`checksum mismatch`、`ambiguous bit high pulse` 或 `GPIO edge buffer overflow` —— 驱动内部已自动按最小间隔重试（默认最多 4 次），全部失败才会返回上述 `SensorError`（HTTP 为 `503`）。偶发一两次后自动恢复通常是 GPIO 边沿中断受系统调度抖动影响；持续失败请重点检查：DATA 是否接在配置的 BCM 引脚（不是物理针脚号）、是否有 4.7kΩ–10kΩ 上拉到 3.3V、DATA 是否被错误上拉到 5V 导致电平异常、连线是否过长或接触不良、供电是否稳定。
- DS18B20 报 `cannot list 1-Wire sysfs directory /sys/bus/w1/devices` 或 `no DS18B20 (28-*) devices found` —— 1-Wire 内核驱动未就绪或总线上没有枚举到 DS18B20。最常见原因是 `/boot/firmware/config.txt`（或 `/boot/config.txt`）里没有加 `dtoverlay=w1-gpio`、加了之后没有重启，或修改后行被写在了 `[pi...]` 条件段之外被条件过滤。检查 `grep -n w1 /boot/firmware/config.txt`、`ls /sys/bus/w1/devices/` 和 `dmesg | grep -i -E 'w1|onewire'`。若目录存在但没有 `28-*` 子目录，则检查传感器供电（VDD 接 3.3V、GND 共地）、DQ 是否接在 overlay 指定的 BCM 引脚（默认 GPIO4 / Pin 7，改过 `gpiopin=` 的要对应改接线）、4.7kΩ 上拉是否接在 DQ 与 3.3V 之间，以及该引脚是否被 DHT11 或其他进程/overlay（如 `dtoverlay=dht11`）占用。
- DS18B20 报 `multiple DS18B20 devices found on 1-Wire bus ...` —— 总线上识别到多颗 `28-*` 设备但配置省略了 `rom`，驱动无法确定读哪一颗。给 `sensors` 中每个 DS18B20 条目分别加上不同的 `"rom"`（取自报错信息或 `ls /sys/bus/w1/devices/` 中列出的目录名）。
- DS18B20 报 `configured DS18B20 ROM '...' not found under ...` —— 配置的 `rom` 当前不在总线上。报错信息里会同时列出当前可用的 ROM（`available DS18B20 devices: ...`），请核对是否抄错序列号、接错探头，或该颗传感器供电/接触不良导致掉线。若刚换过传感器或重接过线，内核一般会自动重新枚举；若长时间不出现可重启树莓派让 1-Wire 总线重新搜索。
- DS18B20 报 `w1_slave reports CRC failure`、`DS18B20 scratchpad CRC8 mismatch`、`temperature out of range` 或 `power-on reset temperature 85.0 C` —— 驱动内部已按约 `0.2` s 间隔自动重试（默认最多 3 次），全部失败才返回 `SensorError`（HTTP 为 `503`）。偶发重试后恢复多为总线干扰或接触抖动；持续失败请重点检查：4.7kΩ 上拉是否缺失或阻值不合适（尤其是整条总线只应保留一个 4.7kΩ，过多并联电阻或阻值过大都会导致波形不良）、是否误把 DQ 上拉到 5V、是否使用了寄生供电导致转换期间电压跌落复位（典型表现就是读出上电默认值 `85.0` °C，改接 3.3V 到 VDD 即可）、探头线是否过长（长线建议用屏蔽双绞线的一对接 VDD/GND、另一对传 DQ 并将未用线对在一端接地）或接头氧化松动、同一 GPIO 是否同时接了 DHT11 等其他单总线器件。
