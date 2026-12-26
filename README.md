# 传感器中枢 (sensor-nexus)

中文 | [English](README-en.md)

运行在树莓派等 Linux 设备上的轻量级传感器 Web API 与监控面板。服务基于 Python 标准库 HTTP 服务，要求 Python >= 3.10，无需 Web 框架或虚拟环境；`smbus2`（I2C）、`spidev`（SPI）与 `gpiod`（GPIO）均按需延迟导入，其余运行时代码仅使用标准库。

支持 **Bosch BME280**（I2C 或 4 线 SPI，温度/气压/湿度）、**Aosong DHT11**（GPIO 单总线，温度/湿度，兼容 `python3-libgpiod` 1.6.x 与 2.x）和 **Maxim/Dallas DS18B20**（1-Wire 总线，温度，走内核 `w1-gpio` + `w1_therm` sysfs，无需额外 Python 库），可在同一服务中混合挂载多个传感器实例。

## 功能概览

- **多传感器与校准**：I2C、SPI、GPIO、1-Wire 混合配置；支持温湿度/气压偏移、基于 Magnus 公式的湿度温补和基于 ISA 公式的海平面气压换算。
- **离线 Web 仪表盘**：根路径 `/` 提供当前读数、实时曲线与历史曲线，支持中英文切换、浅色/深色主题，不加载任何外部 CDN 资源。
- **统一 REST API**：提供 `/api/v1/...` 接口，使用 HTTP/1.1 keep-alive，默认开启 CORS 并返回 `Cache-Control: no-store`。
- **JSONL 落盘与历史查询**：按固定间隔追加记录，单个传感器失败不影响其他实例；历史接口支持时间范围过滤与 LTTB 保形抽稀。
- **稳定运行**：BME280 读取异常自动重连重试，DHT11 按最小采样间隔重试，DS18B20 校验 CRC 并重试；支持严格或非严格启动自检以及 systemd 部署。
- **灵活配置**：支持 JSON 配置、CLI 参数覆盖与扁平校准文件导入（显式指定，绝不自动隐式加载）。

## 快速开始

以下命令在项目根目录执行，要求 Python >= 3.10。完整接线图、驱动细节与更多启动示例见[硬件接线与系统准备](docs/hardware.md)和[快速开始与运行示例](docs/getting-started.md)。

### 1. 准备硬件与依赖

所有传感器均使用 **3.3V 逻辑电平**。在 Raspberry Pi OS 上按所用接口准备：

| 接口 | 系统准备与依赖 | 检查命令 |
|---|---|---|
| BME280 I2C | 在 `sudo raspi-config` 中启用 I2C；执行 `sudo apt install -y python3-smbus2 i2c-tools` | `i2cdetect -y 1`（确认实际地址是 `0x76` 还是 `0x77`） |
| BME280 SPI | 在 `sudo raspi-config` 中启用 SPI；执行 `sudo apt install -y python3-spidev`；模块需引出 CSB 与 SDO | `ls -l /dev/spidev*`（SPI 不能用 `i2cdetect` 枚举） |
| DHT11 GPIO | 执行 `sudo apt install -y python3-libgpiod gpiod`；无需开启 I2C/SPI 或修改设备树 | `gpiodetect`、`gpioinfo` |
| DS18B20 1-Wire | 在 `/boot/firmware/config.txt`（或 `/boot/config.txt`）中加入 `dtoverlay=w1-gpio` 并重启；无需安装 Python 库 | `ls /sys/bus/w1/devices/`（出现 `28-*` 目录） |

- **DHT11 上拉与引脚**：配置中的 `pin` 是 **BCM GPIO 编号**（不是物理针脚号）。DATA 需要 4.7kΩ–10kΩ 上拉到 **3.3V**（市售 3 针模块通常已自带），严禁直接上拉到 5V。不要启用 `dtoverlay=dht11`，否则内核驱动会占用引脚。
- **DHT11 所在 gpiochip**：不同机型的排针可能位于不同 gpiochip（例如树莓派 5），请用 `gpiodetect` / `gpioinfo` 核对后设置 `gpio_chip`（默认 `0`）。
- **DS18B20 与 DHT11 的设备树规则相反**：DS18B20 **必须**启用 `dtoverlay=w1-gpio`（默认占用 BCM GPIO4 即物理 Pin 7，可用 `dtoverlay=w1-gpio,gpiopin=N` 指定其他引脚），由内核完成 1-Wire 时序；配置中不写 `pin`/`gpio_chip` 而用 `rom` 选择器件。DATA（DQ）需外接 **4.7kΩ 上拉到 3.3V**（同一 1-Wire 总线多颗并联只用一个上拉电阻），严禁上拉到 5V。同一条 1-Wire 总线挂多颗 DS18B20 时，请在每个传感器条目中用 `rom`（如 `"28-000000123456"`）指定。
- **非 root 运行**：I2C、SPI、GPIO 用户或服务需分别加入 `i2c`、`spi`、`gpio` 组才能访问对应设备节点；DS18B20 读取的 `/sys/bus/w1/devices/28-*/w1_slave` 默认权限为 `0444`，任何用户可读，无需加入额外用户组。

### 2. 启动服务

```bash
# 默认：I2C 总线 1、地址 0x77 的 BME280，HTTP 监听 0.0.0.0:8000
python3 -m sensor_nexus

# 使用配置文件（推荐多传感器或 systemd 部署）
cp config.example.json config.json
python3 -m sensor_nexus --config config.json

# 通过 CLI 使用 SPI BME280（SPI0 CE0）、GPIO4 上的 DHT11 或 1-Wire DS18B20
python3 -m sensor_nexus --interface spi --bus 0 --chip-select 0
python3 -m sensor_nexus --driver dht11 --pin 4 --gpio-chip 0
python3 -m sensor_nexus --driver ds18b20 --rom 28-000000123456
```

默认 `strict_startup` 为 `false`：传感器暂时不可读时 HTTP 服务仍会启动并打印警告，读数接口在恢复前返回 `503`；设置 `--strict-startup` 或配置 `"strict_startup": true` 可改为启动自检失败即退出。

> 配置文件一旦定义了 `sensors` 数组，就不能再用 `--driver`、`--bus`、`--pin`、`--rom`、偏移量等单传感器 CLI 参数覆盖；请直接修改各传感器条目。

### 3. 访问界面与接口

浏览器打开 `http://127.0.0.1:8000/`（远程访问时把地址换成树莓派地址），或在终端执行：

```bash
curl -s http://127.0.0.1:8000/api/v1/health
curl -s http://127.0.0.1:8000/api/v1/readings
```

如需历史曲线，请先设置 `logging.file`（或传入 `--log-file`）启用 JSONL 落盘。

## 配置简介

下面是合法的混合传感器配置片段（按需保留其中一种传感器即可）。仓库自带的 `config.example.json` 默认只含一个 I2C BME280：

```json
{
  "server": { "host": "0.0.0.0", "port": 8000, "strict_startup": false },
  "logging": { "file": null, "interval_seconds": 300 },
  "sensors": [
    { "id": "indoor", "driver": "bme280", "interface": "i2c", "bus": 1, "address": "0x77" },
    { "id": "desk", "driver": "dht11", "interface": "gpio", "pin": 4, "gpio_chip": 0 },
    { "id": "pipe", "driver": "ds18b20", "interface": "w1", "rom": "28-000000123456" }
  ]
}
```

关键规则：

- `id` 须匹配 `[A-Za-z0-9_-]+` 且不可重复；未知配置键和非布尔值填入布尔字段都会被拒绝。
- I2C 使用 `bus`（默认 `1`）和 `address`（默认 `"0x77"`）；SPI 使用 `bus`（默认 `0`）、`chip_select`、`max_speed_hz`、`spi_mode`（只支持 `0` 或 `3`），不能写 `address`；GPIO（DHT11）使用 `pin`（必填）和 `gpio_chip`，不能写 `bus` 或 `address`；1-Wire（DS18B20）使用可选的 `rom`，不能写 `bus`、`address`、`pin` 或 `gpio_chip`。
- DHT11 不支持气压偏移与海拔换算（`pressure_offset` 只能为 `0.0`，`altitude_m` 只能为 `null`）；DS18B20 只测温，非零 `pressure_offset`、非零 `humidity_offset` 和非空 `altitude_m` 都会被拒绝；`altitude_m` 的海平面气压换算不受 `calibration.enabled: false` 影响。
- 配置优先级为 **显式 CLI 参数 > 配置文件 > 内置默认值**。

完整字段表、校准规则、优先级细节和 CLI 参数见[配置说明与 CLI 参考](docs/configuration.md)。

## HTTP API 概览

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/v1/health` | 进程存活状态、版本与运行时长 |
| `GET` | `/api/v1/sensors` | 已配置传感器列表、硬件参数与最近读取状态 |
| `GET` | `/api/v1/sensors/{id}` | 实时读取单个传感器（未知 `id` 返回 `404`，读取失败返回 `503`） |
| `GET` | `/api/v1/readings` | 实时读取全部传感器（部分成功返回 `200` 并附 `errors`，全部失败返回 `503`） |
| `GET` | `/api/v1/history` | 从服务端 `logging.file` 读取历史记录（不接受客户端文件路径） |
| `GET` | `/` | Web 仪表盘（静态资源为 `/style.css`、`/app.js`） |

API 只支持 `GET` 与 CORS 预检 `OPTIONS`。其余未匹配的 GET 路径返回 `404`，`POST`/`PUT`/`DELETE`/`PATCH` 返回 `405`。响应 JSON 结构、查询参数与状态码说明见 [HTTP API 文档](docs/api.md)；界面交互说明见 [Web 仪表盘文档](docs/web-dashboard.md)。

## 部署与测试

在目标树莓派上推荐使用安装脚本（需 root，不会覆盖已有 `/etc/sensor-nexus/config.json`，也不会杀掉占用端口的进程）：

```bash
sudo ./deploy/install.sh --start
systemctl status sensor-nexus --no-pager -l
journalctl -u sensor-nexus -f
```

手动部署、systemd 加固与非 root drop-in 配置见[部署与故障排查](docs/deployment.md)。

本地测试不需要真实硬件或硬件库（完整套件约需 5–15 秒）：

```bash
python3 -m unittest discover -v
```

## 详细文档

| 文档 | 内容 |
|---|---|
| [快速开始与运行示例](docs/getting-started.md) | CLI 覆盖、I2C/SPI/GPIO/1-Wire 启动示例、扁平校准文件导入 |
| [硬件接线与系统准备](docs/hardware.md) | 引脚接线表、上拉与电平注意事项、总线开启、依赖、设备权限与驱动特性 |
| [配置说明与 CLI 参考](docs/configuration.md) | 全部配置字段、接口互斥规则、校准、合并优先级、CLI 参数与 JSONL 格式 |
| [HTTP API](docs/api.md) | 路由、状态码、响应头、JSON 示例与历史查询参数 |
| [Web 仪表盘](docs/web-dashboard.md) | 实时/历史曲线、交互操作、语言与主题 |
| [部署与故障排查](docs/deployment.md) | 安装脚本、手动部署、systemd、非 root 运行与常见报错处理 |
| [开发与扩展](docs/development.md) | 架构与目录结构、测试、新增传感器驱动与项目实现约定 |

全部文档索引见 [docs/README.md](docs/README.md)。
