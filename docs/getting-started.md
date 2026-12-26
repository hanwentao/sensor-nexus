# 快速开始与运行示例

[返回 README](../README.md) · 语言：中文 / [English](en/getting-started.md)

相关文档：[硬件接线与系统准备](hardware.md) · [配置说明](configuration.md)

---

以下命令都在项目根目录执行。开发和手动运行无需安装步骤，直接通过 `python3 -m sensor_nexus` 启动（要求 Python >= 3.10）。要与真实硬件通信，BME280 I2C、BME280 SPI、DHT11 GPIO 需分别安装对应的硬件库（`smbus2`、`spidev`、`python3-libgpiod`）；DS18B20 走内核 1-Wire sysfs（`w1_therm`），不需要 Python 硬件库，但必须先启用 `dtoverlay=w1-gpio` 并重启（见[硬件接线与系统准备](hardware.md)）。

## 1. 默认参数直接运行

```bash
python3 -m sensor_nexus
```

默认参数：HTTP 监听 `0.0.0.0:8000`，配置一个 `id` 为 `bme280`、位于 I2C 总线 `1`、地址 `0x77` 的 BME280，`strict_startup` 关闭，文件落盘关闭。

浏览器直接打开 Web 仪表盘根地址：`http://<设备地址>:8000/`（本机为 `http://127.0.0.1:8000/`）。如需查看历史曲线，请先在配置中设置 `logging.file` 或传入 `--log-file`。

也可在另一个终端验证接口：

```bash
curl -s http://127.0.0.1:8000/api/v1/health
curl -s http://127.0.0.1:8000/api/v1/sensors/bme280
```

## 2. 通过 CLI 覆盖参数或导入扁平校准文件

以下数值校准参数与海拔均为合成示例值：

```bash
python3 -m sensor_nexus \
  --host 0.0.0.0 --port 8000 \
  --bus 1 --address 0x76 \
  --temp-offset 0.5 --pressure-offset -1.0 --humidity-offset 2.0 \
  --altitude 100.0 \
  --log-file /tmp/sensor-nexus-data.jsonl --log-interval 60
```

通过 SPI 连接隐式默认传感器（例如 SPI0 的 CE0，即 `/dev/spidev0.0`）：

```bash
python3 -m sensor_nexus \
  --interface spi --bus 0 --chip-select 0 \
  --host 0.0.0.0 --port 8000
```

通过 GPIO 连接隐式默认 DHT11（例如 BCM GPIO4，对应物理 Pin 7）：

```bash
python3 -m sensor_nexus \
  --driver dht11 --pin 4 --gpio-chip 0 \
  --host 0.0.0.0 --port 8000 --strict-startup
```

此时隐式默认传感器为 `id: "dht11"`、`driver: "dht11"`、`interface: "gpio"`（可显式写 `--interface gpio`），`pin` 必填，省略 `--gpio-chip` 时默认 `0`。只有默认 BME280 时仍保持原有默认参数不变。

通过 1-Wire 连接隐式默认 DS18B20（前提是已在 `/boot/firmware/config.txt` 启用 `dtoverlay=w1-gpio` 并重启；以下 ROM 为格式示例，请换成 `ls /sys/bus/w1/devices/` 看到的实际目录名）：

```bash
# 指定 ROM（总线上有多颗 DS18B20 时必须指定）
python3 -m sensor_nexus \
  --driver ds18b20 --rom 28-000000123456 \
  --host 0.0.0.0 --port 8000

# 总线上只有一颗 DS18B20 时可省略 --rom 自动识别
python3 -m sensor_nexus --driver ds18b20 --host 0.0.0.0 --port 8000
```

此时隐式默认传感器为 `id: "ds18b20"`、`driver: "ds18b20"`、`interface: "w1"`（可显式写 `--interface w1`），`bus`、`address`、`pin`、`gpio_chip` 均不可传。DS18B20 只输出 `temperature_c`，因此只能使用 `--temp-offset` 做温度校准，不能传非零 `--pressure-offset`、非零 `--humidity-offset` 或 `--altitude`。

也可以用扁平校准 JSON 文件代替逐个偏移量参数：

```bash
python3 -m sensor_nexus --calibration-file /tmp/calibration.json
```

扁平校准文件可包含 `enabled`、`temp_offset`、`pressure_offset`、`humidity_offset`、`rh_temp_compensation` 和 `altitude_m`。如果还包含 `log_file` 或 `log_interval_seconds`，前者在未通过 `--log-file` 或配置文件 `logging.file` 指定非空路径时生效，后者在未显式传 `--log-interval` 且配置文件未设置 `logging.interval_seconds` 时生效。

程序**绝不会**隐式加载校准文件。校准 JSON 必须通过 `--config` 或 `--calibration-file` 显式提供，或通过校准 CLI 参数设置。

## 3. 使用 JSON 配置文件

```bash
cp config.example.json config.json
# 编辑 config.json 后（config.json 已被 .gitignore 忽略）：
python3 -m sensor_nexus --config config.json
```

多传感器配置或 systemd 部署推荐使用 JSON 配置文件。
