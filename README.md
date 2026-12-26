# 传感器中枢 (sensor-nexus)

中文 | [English](README-en.md)

运行在树莓派等 Linux 设备上的轻量级传感器 Web API 服务。服务基于 **Python 标准库 HTTP 服务 + `smbus2`（I2C）/ `spidev`（SPI）/ `python3-libgpiod`（GPIO）**，无需 Web 框架或虚拟环境，要求 Python >= 3.10，可直接使用 Raspberry Pi OS 自带的系统 Python 运行。除访问硬件所需的 `smbus2` / `spidev` / `gpiod` 外，运行时代码仅依赖 Python 标准库（`pyproject.toml` 中 `dependencies = []`），且三者都在首次访问对应硬件时才延迟导入。

当前支持 **Bosch BME280**（温度、气压、相对湿度，`driver: "bme280"`）和 **Aosong DHT11**（温度、相对湿度，`driver: "dht11"`）。BME280 同一驱动支持 **I2C 和 4 线 SPI** 两种接口，通过传感器配置中的 `interface` 字段（`"i2c"` 或 `"spi"`，默认 `"i2c"`）选择；驱动会校验芯片 ID（`0x60`），因此不会接受 BMP280 或其他总线设备。DHT11 通过 **GPIO 单总线**（`interface: "gpio"`，省略 `interface` 时自动采用）连接，直接使用系统 `python3-libgpiod`（兼容 libgpiod 1.6.x 与 2.x Python 绑定），不需要修改设备树 overlay 或重启。代码按驱动插件架构组织，便于后续接入其他传感器。

## 功能特性

- **BME280 驱动（I2C / SPI）**：forced 模式按需实时测量、芯片 ID（`0x60`）校验、Bosch 官方浮点补偿公式，采用 2x 温度、16x 气压、1x 湿度过采样与 IIR 滤波系数 16。SPI 支持模式 0 与模式 3（最高 10 MHz），打开设备后先做一次 `CHIP_ID` dummy 读以把芯片从上电默认的 I2C 接口切换到 SPI 接口，再正式校验芯片 ID。发生 I/O、运行时或超时异常时自动关闭总线句柄、重新打开并重试一次，仍失败则抛出 `SensorError`；访问由互斥锁保护，支持多线程 HTTP 请求。
- **DHT11 驱动（GPIO）**：18 ms 起始低电平触发测量，基于内核边沿时间戳解码（不依赖用户态逐位轮询计时）；自动兼容 `python3-libgpiod` 1.6.x（Bookworm 默认，输出后背靠背释放并重新请求边沿监听）与 2.x（`LineSettings` + `reconfigure_lines` 原地重配，不释放线路）。按约 80 µs 响应高脉冲同步（兼容漏掉响应低电平首下降沿的情况），校验位时序、校验和与温湿度范围，支持小数位非零的新版 DHT11 与负温度编码。每次 `read()` 都发起新测量，强制相邻启动信号间隔至少约 1.1 s，失败自动关闭句柄重开并最多尝试 4 次，仍失败抛出 `SensorError`。
- **校准与环境换算**：温度、气压、湿度偏移量；基于 Magnus 公式（保持水蒸气分压不变）的温度偏移湿度补偿；基于 ISA 公式按海拔换算海平面气压（QNH）。`Calibration.apply()` 只处理读数中存在的物理量：DHT11 支持温度/湿度偏移与湿度温补，不支持气压偏移与海拔换算（配置阶段即拒绝非零 `pressure_offset` 与非空 `altitude_m`）。
- **多传感器实例**：可同时配置多个 BME280（不同 I2C 总线/地址、不同 SPI 总线/片选）与 DHT11（不同 GPIO 引脚或 gpiochip），支持 I2C、SPI、GPIO 混合挂载，每个实例有独立的 `id`、校准参数和 `log_enabled` 开关。
- **Web 监控仪表盘**：内置浏览器界面（根路径 `/`），醒目展示当前读数与较上次变化，绘制实时变化曲线（默认每 5 秒更新、可调间隔与窗口、可暂停）和从 JSONL 日志读取的历史曲线（预设时段与自定义起止时间、保形抽稀）。支持中文/English 一键切换与浅色/深色主题（记忆选择），纯原生 HTML/CSS/Canvas 渲染，不加载任何外部脚本、字体或样式，离线局域网可用。
- **统一 JSON REST API**：提供 `/api/v1/...` 版本化路由，使用 HTTP/1.1 与 `Content-Length`，返回 `Content-Type: application/json; charset=utf-8`，默认开启 CORS（`Access-Control-Allow-Origin: *`）和 `Cache-Control: no-store`。除根路径 `/`（及其静态资源 `/style.css`、`/app.js`）提供仪表盘外，其余未匹配的 GET 路径仍返回 404，`POST`/`PUT`/`DELETE`/`PATCH` 返回 405。
- **定时 JSONL 落盘**：后台线程按固定间隔把读数追加为 JSON Lines（JSONL），启动后立即记录首轮。单个传感器读取失败只向 stderr（systemd 下进入 journald）记录错误，不影响其他传感器写入。
- **灵活运行与配置导入**：支持免安装直接运行，也提供 systemd 单元模板和安装脚本；支持通过 `--config` 或 `--calibration-file` 导入扁平校准 JSON 文件。

## 目录结构

```text
sensor-nexus/
├── sensor_nexus/               # Python 包（可直接用 python3 -m sensor_nexus 运行）
│   ├── cli.py                  # CLI 参数、启动自检、信号处理与优雅退出
│   ├── config.py               # JSON 配置加载、CLI 合并、参数校验与扁平校准导入
│   ├── calibration.py          # 偏移量、Magnus 湿度温补与 ISA 海平面气压换算
│   ├── http_server.py          # ThreadingHTTPServer、REST 处理器与 Web 界面/历史接口路由
│   ├── datalogger.py           # 后台周期 JSONL 落盘器
│   ├── history.py              # 从 JSONL 日志末尾分块倒序读取历史记录并做 LTTB 抽稀
│   ├── web/                    # 离线静态 Web 仪表盘（index.html、style.css、app.js）
│   └── sensors/
│       ├── base.py             # Sensor 抽象基类、SensorError 与统一读数/状态封装
│       ├── bme280.py           # BME280 I2C/SPI 驱动与补偿计算
│       ├── dht11.py            # DHT11 GPIO 驱动（python3-libgpiod v1/v2 适配与帧解码）
│       └── __init__.py         # 驱动注册表 DRIVERS 与 create_sensor 工厂
├── deploy/
│   ├── sensor-nexus.service    # systemd 单元模板
│   └── install.sh              # 在目标树莓派上运行的安装脚本
├── tests/                      # 标准库 unittest 测试（含内存模拟 SMBus、SpiDev 与 gpiod v1/v2）
├── config.example.json         # 示例 JSON 配置
└── pyproject.toml              # 包元数据（要求 Python >= 3.10）
```

## 硬件与系统准备（树莓派）

### 1. 接线（3.3V 电平）

BME280 的 I2C 与 SPI 使用芯片上不同的引脚功能，同一颗 BME280 不能同时接两种总线。请确认逻辑电平为 3.3V。

#### I2C 接线

| BME280 引脚 | 树莓派物理引脚 | 说明 |
|---|---|---|
| VCC / VIN | Pin 1（3.3V） | 若模块为 5V 耐压且自带稳压器，也可按模块规格书接 Pin 2（5V） |
| GND | Pin 6（GND） | 地 |
| SDA（SDI） | Pin 3（GPIO2 / SDA1） | I2C 数据 |
| SCL（SCK） | Pin 5（GPIO3 / SCL1） | I2C 时钟 |
| SDO | 悬空或接高为 `0x77`，接地为 `0x76` | 在大多数模块上决定 I2C 从机地址，请以转接板丝印为准 |
| CSB | 接 VDDIO / 3.3V（部分模块板上已上拉） | 数据手册要求 I2C 模式下 CSB 接高以选择 I2C 接口 |

#### SPI 接线（4 线 SPI，以下以 SPI0 为例）

| BME280 引脚 | 树莓派物理引脚 | 说明 |
|---|---|---|
| VCC / VIN | Pin 1（3.3V） | 3.3V 供电 |
| GND | Pin 6（GND） | 地 |
| SDI / SDA | Pin 19（GPIO10 / SPI0_MOSI） | SPI 主机输出（MOSI）接传感器数据输入 |
| SDO | Pin 21（GPIO9 / SPI0_MISO） | SPI 传感器数据输出接主机输入（MISO）；SPI 下它不再是 I2C 地址选择脚 |
| SCK / SCL | Pin 23（GPIO11 / SPI0_SCLK） | SPI 时钟 |
| CSB | Pin 24（GPIO8 / SPI0_CE0）或 Pin 26（GPIO7 / SPI0_CE1） | 低电平有效片选，必须连接；CE0 对应 `chip_select: 0`，CE1 对应 `chip_select: 1` |

> 注意：很多廉价 BME280 转接板只引出 4 个 I2C 针脚（VCC、GND、SCL、SDA），或在 PCB 上把 CSB 固定接高、未引出 SDO/CSB，这类模块无法使用 SPI。请选择明确支持 SPI、引出了 CSB 与 SDO 的模块，并参考其丝印/原理图确认引脚对应关系。

#### DHT11 接线（GPIO 单总线，3.3V）

以常见的 3 针 DHT11 模块接在 BCM GPIO4 上为例：

| DHT11 模块引脚 | 树莓派物理引脚 | 说明 |
|---|---|---|
| VCC（+ / 标有 3V3 或电源正） | Pin 1（3.3V） | 使用 3.3V 供电可避免数据线上拉到 5V 损坏 GPIO |
| DATA（OUT / S / SIG） | Pin 7（BCM GPIO4） | 配置中的 `pin` 填 BCM 编号 `4`，不是物理针脚号 `7` 或 `4` |
| GND（- / 电源负） | Pin 6（GND） | 地 |

接线与使用要点：

- **`pin` 使用 BCM GPIO 编号**（即 gpiochip 上的线路偏移量，line offset），例如 GPIO4 对应物理 Pin 7、BCM 编号为 `4`。可通过 `pinout` 命令或官方针脚图核对物理针脚与 BCM 编号的对应关系。
- **上拉电阻**：DHT11 数据总线空闲为高电平，需要 DATA 到 3.3V 的上拉。市售 3 针模块通常在板上已带 4.7kΩ 或 10kΩ 上拉电阻；裸 4 针 DHT11（中间有空脚 NC 的封装）一般**需要外接** 4.7kΩ–10kΩ 上拉电阻到 3.3V。在 libgpiod 1.6.x 后端 release/re-request 的极短间隙中，外部上拉也能保证总线稳定保持高电平。
- **严禁把 DATA 直接上拉到 5V 接入树莓派 GPIO**：树莓派 GPIO 不耐 5V。若模块只能接 5V 供电，必须加分压或电平转换电路，或直接把 VCC 接 3.3V（DHT11 工作电压通常为 3.3V–5.5V）。
- **避开已占用或特殊功能的引脚**：若同时使用 I2C，GPIO2/GPIO3（Pin 3/Pin 5）已被占用，不要再分配给 DHT11；同样避免与 SPI、UART 或其他服务使用的引脚冲突。也不要对同一引脚启用内核 `dtoverlay=dht11` overlay——内核驱动会独占该 GPIO 并导致本服务报 `Device or resource busy`。
- 驱动通过内部上拉标志尝试启用片内上拉（不支持时自动降级），但片内上拉阻值较大（约几十 kΩ），长线或高干扰环境下仍应使用外部 4.7kΩ–10kΩ 上拉并保持连线尽量短。

### 2. 开启总线并安装依赖

I2C 在 Raspberry Pi OS 上执行：

```bash
sudo raspi-config          # Interface Options -> I2C -> Enable（如提示请重启）
sudo apt update
sudo apt install -y python3-smbus2 i2c-tools
i2cdetect -y 1             # 确认总线 1 上出现 76 或 77 等实际地址
```

务必在目标硬件上确认真实 I2C 总线和地址，不要默认假设为 `0x77`。若地址上没有接入设备，读取通常会失败并报 `Errno 121 Remote I/O error`。

SPI 在 Raspberry Pi OS 上执行：

```bash
sudo raspi-config          # Interface Options -> SPI -> Enable（如提示请重启）
sudo apt update
sudo apt install -y python3-spidev
ls -l /dev/spidev*         # 确认出现 /dev/spidev0.0、/dev/spidev0.1 等实际设备节点
```

SPI 设备无法通过 `i2cdetect` 枚举；请用 `ls -l /dev/spidev*` 确认设备节点存在，并用正确的 `bus`、`chip_select` 启动服务后检查读数（或开启 `strict_startup` 做启动自检）。

DHT11 使用 GPIO 单总线，**不需要**在 `raspi-config` 中开启 I2C/SPI，也不需要配置 `dtoverlay=dht11` 或重启（本驱动直接在用户态通过 `python3-libgpiod` 读取 GPIO 边沿）：

```bash
sudo apt update
sudo apt install -y python3-libgpiod gpiod
ls -l /dev/gpiochip*             # 确认 GPIO 字符设备节点存在
gpiodetect                       # 列出系统 gpiochip（可选，来自 gpiod 命令行工具包）
gpioinfo                         # 查看线路占用状态，避免选用已被占用的线路
```

上面 `python3-libgpiod` 提供 Python 模块 `gpiod`；`gpiod` 这个 apt 包提供的是 `gpioinfo`、`gpiodetect` 等排查命令，两者不要混淆。Raspberry Pi OS Bookworm 默认 apt 源中的 `python3-libgpiod` 是 1.6.3，Trixie 及 `bookworm-backports` 中是 2.x，本驱动**自动兼容两代 API**，Bookworm 用户直接安装默认 apt 包即可，无需切换 backports。

不同机型上树莓派排针 GPIO 对应的 gpiochip 编号可能不同（例如树莓派 5 使用 RP1 芯片），请用 `gpiodetect` / `gpioinfo` 核对 GPIO 线路所在的芯片编号，并在配置中用 `gpio_chip`（默认 `0`，对应 `/dev/gpiochip0`）指定。

运行时代码只使用标准库，`smbus2`（I2C）、`spidev`（SPI）与 `gpiod`（GPIO）分别在首次打开对应传感器硬件时延迟导入。在 Raspberry Pi OS 上按上文用 apt 安装即可；在使用 pip 的环境中，也可通过可选依赖安装：BME280 用 `pip install '.[bme280]'`（`smbus2>=0.4`）与 `pip install '.[bme280-spi]'`（`spidev>=3.5`），DHT11 用 `pip install '.[dht11]'`（`gpiod>=1.6`）。注意 pip 安装 `gpiod` 会从源码编译扩展，需要系统已安装 `libgpiod-dev` 与 Python 头文件，因此在树莓派上优先推荐 apt 的 `python3-libgpiod`。

### 3. 非 root 运行权限

默认 systemd 单元以 `root` 运行。若要以非特权用户运行，需要把该用户加入对应设备节点所属的组：

- I2C：`/dev/i2c-*` 通常归属 `root:i2c`（`0660`），用户需在 `i2c` 组。
- SPI：`/dev/spidev*` 通常归属 `root:spi`（`0660`），用户需在 `spi` 组（注意它与 I2C 的 `i2c` 是不同的组）。
- GPIO（DHT11）：`/dev/gpiochip*` 通常归属 `root:gpio`（`0660`），用户需在 `gpio` 组。

```bash
sudo usermod -aG i2c <user>       # 仅 I2C
sudo usermod -aG spi <user>       # 仅 SPI
sudo usermod -aG gpio <user>      # 仅 GPIO（DHT11）
# 或同时使用多种接口（按需组合）：
sudo usermod -aG i2c,spi,gpio <user>
```

可用 `ls -l /dev/i2c-* /dev/spidev* /dev/gpiochip*` 核对实际属组与权限。用户需重新登录，或在 systemd 服务中配置补充组并重启服务后，组成员身份才会生效。systemd 相关设置见下文“以非 root 用户运行”一节。

## 快速开始

以下命令都在项目根目录执行。开发和手动运行无需安装步骤，直接通过 `python3 -m sensor_nexus` 启动（要求 Python >= 3.10），但要与真实硬件通信必须先安装对应的硬件库（BME280 I2C 用 `smbus2`，BME280 SPI 用 `spidev`，DHT11 GPIO 用 `python3-libgpiod`）。

### 1. 默认参数直接运行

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

### 2. 通过 CLI 覆盖参数或导入扁平校准文件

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

也可以用扁平校准 JSON 文件代替逐个偏移量参数：

```bash
python3 -m sensor_nexus --calibration-file /tmp/calibration.json
```

扁平校准文件可包含 `enabled`、`temp_offset`、`pressure_offset`、`humidity_offset`、`rh_temp_compensation` 和 `altitude_m`。如果还包含 `log_file` 或 `log_interval_seconds`，前者在未通过 `--log-file` 或配置文件 `logging.file` 指定非空路径时生效，后者在未显式传 `--log-interval` 且配置文件未设置 `logging.interval_seconds` 时生效。

程序**绝不会**隐式加载校准文件。校准 JSON 必须通过 `--config` 或 `--calibration-file` 显式提供，或通过校准 CLI 参数设置。

### 3. 使用 JSON 配置文件

```bash
cp config.example.json config.json
# 编辑 config.json 后（config.json 已被 .gitignore 忽略）：
python3 -m sensor_nexus --config config.json
```

多传感器配置或 systemd 部署推荐使用 JSON 配置文件。

## 配置说明

`config.example.json` 中的完整单传感器示例如下：

```json
{
  "server": {
    "host": "0.0.0.0",
    "port": 8000,
    "strict_startup": false
  },
  "logging": {
    "file": null,
    "interval_seconds": 300
  },
  "sensors": [
    {
      "id": "bme280",
      "driver": "bme280",
      "bus": 1,
      "address": "0x77",
      "log_enabled": true,
      "calibration": {
        "enabled": true,
        "temp_offset": 0.0,
        "pressure_offset": 0.0,
        "humidity_offset": 0.0,
        "rh_temp_compensation": true,
        "altitude_m": null
      }
    }
  ]
}
```

`server`、`logging`、每个 `sensors[i]` 元素、每个 `calibration` 对象以及扁平校准文件中的未知键都会被拒绝，并报 `Error: invalid configuration: ...`。布尔字段（`strict_startup`、`log_enabled`、`enabled`、`rh_temp_compensation`）必须使用 JSON 布尔值（`true` 或 `false`），不能写成 `0` 或 `1`。

### `server` 字段

| 字段 | 类型 / 默认值 | 说明 |
|---|---|---|
| `host` | 字符串，`"0.0.0.0"` | HTTP 绑定地址；必须是非空字符串 |
| `port` | 整数，`8000` | HTTP 端口，范围 `0`–`65535`；`0` 表示绑定随机可用端口（主要用于测试） |
| `strict_startup` | 布尔值，`false` | 为 `true` 时启动读数自检失败即中止启动（退出码 1）；为 `false` 时即使传感器暂不可读也照常启动 HTTP，并在后续请求中按需重试 |

#### `strict_startup` 控制什么、不控制什么

- `strict_startup: true` 时，进程创建完所有传感器对象后会依次调用 `read()` 自检，并在首个失败处停止。任一传感器失败时，进程关闭所有已创建的传感器，输出 `Error: sensor startup check failed: ...`，在对外提供 HTTP 服务前以状态码 `1` 退出。
- `strict_startup: false`（默认）时，进程仍会对每个传感器尝试一次启动预热 `read()` 以填充初始状态。失败只向 stderr 打印一行 `Warning: sensor '<id>' not readable at startup: ...`。HTTP 服务照常启动，后续请求会发起新的实时读取。
- 运行时重试行为与 `strict_startup` 无关：BME280 驱动内部会对读取异常关闭总线并重连重试一次；传感器仍不可读时端点返回 `503`。硬件恢复后后续请求会自动成功，无需重启服务。
- `strict_startup` 只控制启动时的传感器读取自检。它**不会**让配置错误、HTTP 端口绑定失败或数据落盘文件打开/权限错误变成非致命错误；这些情况始终会导致启动中止。

在 systemd 下使用仓库默认的 `Restart=always` 和 `RestartSec=5` 时，`strict_startup: true` 配合不可读传感器会让服务退出并每 5 秒重启一次，直到传感器恢复可读。使用 `strict_startup: false` 时，HTTP API 保持在线，健康检查和状态端点可用，而传感器读数端点报告读取失败。

### `logging` 字段

| 字段 | 类型 / 默认值 | 说明 |
|---|---|---|
| `file` | 字符串或 `null`，`null` | 要追加写入的 JSONL 文件路径；`null` 表示关闭落盘（Web 历史曲线也同时不可用）。支持展开 `~`，相对路径按进程当前工作目录解析；服务运行建议使用绝对路径 |
| `interval_seconds` | 数值，`300` | 后台两次落盘之间的间隔秒数，必须大于 `0` |

落盘启动行为：

- 设置 `logging.file` 时，程序会先创建其父目录（`os.makedirs(..., exist_ok=True)`），并在进入 `serve_forever()` 之前以追加模式打开文件。
- 打开文件需要对已有文件（或待创建文件的父目录）具备写权限。非 root 用户直接把 `logging.file` 指向 `/var/log` 这类 root 所有的目录会因 `Permission denied` 失败。
- 如果数据落盘器无法启动，进程会关闭 HTTP 监听 socket 和所有传感器，并以 `Error: cannot start data logger: ...` 退出（退出码 1），不受 `strict_startup` 影响。

### `sensors` 数组元素

`sensors` 一旦存在就必须是非空数组，且各元素的 `id` 不可重复。每个元素支持以下字段：

| 字段 | 类型 / 默认值 | 说明 |
|---|---|---|
| `id` | 字符串，必填 | 实例标识符，须匹配 `^[A-Za-z0-9_-]+$`；用于 URL 和 JSON 输出 |
| `driver` | 字符串，`"bme280"` | 驱动名；必须在 `sensor_nexus.sensors.DRIVERS` 中注册（当前支持 `"bme280"` 和 `"dht11"`） |
| `interface` | 字符串，省略时 `bme280` 为 `"i2c"`、`dht11` 为 `"gpio"` | 接口类型：`"i2c"`、`"spi"` 或 `"gpio"`。`bme280` 只允许 `"i2c"`/`"spi"`，`dht11` 只允许 `"gpio"`，驱动与接口不匹配即报错 |
| `bus` | 整数，I2C 为 `1`、SPI 为 `0` | 总线号，须 `>= 0`；I2C 下对应 `/dev/i2c-<bus>`，SPI 下对应 `/dev/spidev<bus>.<chip_select>` 的总线号。省略时按 `interface` 取默认 `1`（I2C）或 `0`（SPI）。**不用于 `gpio` 接口**，`interface: "gpio"` 下显式写 `bus` 会报错 |
| `address` | 字符串或整数，`"0x77"` | I2C 从机地址，范围 `0x03`–`0x77`；支持十六进制字符串（`"0x76"`）、十进制整数（`118`）或十进制字符串（`"118"`），不接受布尔值。**仅 `interface: "i2c"` 可写**；在 `interface: "spi"` 或 `"gpio"` 下显式写 `address` 都会被拒绝 |
| `chip_select` | 整数，`0`（SPI 默认） | SPI 片选（设备）号，范围 `0`–`255`，即 `/dev/spidev<bus>.<chip_select>` 中的 `<chip_select>`（如 CE0 为 `0`、CE1 为 `1`）。**仅 `interface: "spi"` 可设置** |
| `max_speed_hz` | 整数，`1000000` | SPI 时钟频率（Hz），范围 `1`–`10000000`（BME280 SPI 最大时钟 10 MHz）。**仅 `interface: "spi"` 可设置** |
| `spi_mode` | 整数，`0` | SPI 模式，只能是 `0`（CPOL=0, CPHA=0）或 `3`（CPOL=1, CPHA=1），BME280 不支持模式 1/2。**仅 `interface: "spi"` 可设置** |
| `pin` | 整数，无默认（GPIO 必填） | BCM GPIO 编号（gpiochip 线路偏移量），范围 `0`–`1023`，必须是整数且不能为布尔值。**仅 `interface: "gpio"`（DHT11）可用且必填**；I2C/SPI 下写出报错 |
| `gpio_chip` | 整数，`0` | GPIO 芯片编号，`0` 对应 `/dev/gpiochip0`、`1` 对应 `/dev/gpiochip1`，范围 `0`–`1023`，必须是整数且不能为布尔值。**仅 `interface: "gpio"` 可设置** |
| `log_enabled` | 布尔值，`true` | 是否参与向 `logging.file` 的周期写入；为 `false` 时 HTTP 端点仍可正常访问该传感器 |
| `calibration` | 对象，见下节默认值 | 该传感器实例独立的校准参数（DHT11 不支持气压校准项，见下节） |
| `options` | 对象，`{}` | 预留给驱动扩展的自由格式字典，必须是 JSON 对象；内置 `bme280` 与 `dht11` 驱动当前均忽略此字段（总线/GPIO 参数使用上面的独立字段） |

补充规则：

- `chip_select`、`max_speed_hz`、`spi_mode` 必须是整数（不接受布尔值 `true`/`false`）；它们只在 `interface: "spi"` 时允许出现，在 `interface: "i2c"` 或 `"gpio"` 下写出即报错。反过来，非 I2C 接口（`spi`、`gpio`）都不能写 `address`。
- `pin` 和 `gpio_chip` 只在 `interface: "gpio"` 时允许出现；GPIO 下也不允许写 `bus`。在 `SensorConfig` 内部，GPIO 传感器的 `bus` 与 `address` 会被规范化为 `None`。
- 在 `GET /api/v1/sensors` 中：I2C 传感器返回 `"interface": "i2c"`、`"bus"` 和两位小写十六进制字符串 `"address"`（如 `"0x76"`，即使配置时写的是十进制整数）；SPI 传感器返回 `"interface": "spi"`、`"bus"`、`"chip_select"`、`"max_speed_hz"`、`"spi_mode"`，不返回 `address`；GPIO 传感器返回 `"interface": "gpio"`、`"gpio_chip"`、`"pin"`，不返回 `bus` 和 `address`。

`interface: "spi"` 的单传感器配置示例（接在 SPI0 CE0 上，对应 `/dev/spidev0.0`）：

```json
{
  "id": "bme280_spi",
  "driver": "bme280",
  "interface": "spi",
  "bus": 0,
  "chip_select": 0,
  "max_speed_hz": 1000000,
  "spi_mode": 0,
  "log_enabled": true,
  "calibration": {
    "enabled": true,
    "altitude_m": 100.0
  }
}
```

也可以在同一个 `sensors` 数组里混合 I2C 与 SPI 传感器（例如 I2C 地址 `0x77` 一颗、SPI0 CE1 一颗）：

```json
{
  "sensors": [
    {
      "id": "indoor_i2c",
      "driver": "bme280",
      "interface": "i2c",
      "bus": 1,
      "address": "0x77"
    },
    {
      "id": "outdoor_spi",
      "driver": "bme280",
      "interface": "spi",
      "bus": 0,
      "chip_select": 1,
      "spi_mode": 0,
      "max_speed_hz": 1000000
    }
  ]
}
```

DHT11 单传感器配置示例（接在 BCM GPIO4 上，省略 `interface` 自动为 `"gpio"`）：

```json
{
  "sensors": [
    {
      "id": "living_dht11",
      "driver": "dht11",
      "pin": 4,
      "gpio_chip": 0,
      "log_enabled": true,
      "calibration": {
        "enabled": true,
        "temp_offset": 0.0,
        "humidity_offset": 0.0,
        "rh_temp_compensation": true
      }
    }
  ]
}
```

也可以把 BME280 与 DHT11 放在同一个 `sensors` 数组里混合使用：

```json
{
  "sensors": [
    {
      "id": "indoor_bme280",
      "driver": "bme280",
      "interface": "i2c",
      "bus": 1,
      "address": "0x77"
    },
    {
      "id": "bedroom_dht11",
      "driver": "dht11",
      "pin": 17
    }
  ]
}
```

> 注意：仓库自带的 `config.example.json` 默认只包含一个 I2C BME280，以免未接 DHT11 的部署在默认 GPIO 上发起采样；接入 DHT11 时请按上面的示例在 `sensors` 中添加对应条目。

### `calibration` 字段

| 字段 | 类型 / 默认值 | 说明 |
|---|---|---|
| `enabled` | 布尔值，`true` | 是否应用温度/湿度/气压偏移量以及湿度温度补偿 |
| `temp_offset` | 数值，`0.0` | 温度偏移量（°C）：`显示温度 = 原始温度 + temp_offset` |
| `pressure_offset` | 数值，`0.0` | 本站气压偏移量（hPa）：`显示气压 = 原始气压 + pressure_offset` |
| `humidity_offset` | 数值，`0.0` | 相对湿度偏移量（%RH），在温度补偿之后叠加，结果钳制在 `0`–`100` |
| `rh_temp_compensation` | 布尔值，`true` | 当 `enabled` 为 `true` 且 `temp_offset != 0` 时，用 Magnus 饱和水汽压公式重算相对湿度，以保持水蒸气分压不变 |
| `altitude_m` | 数值或 `null`，`null` | 测点海拔（米）。设置非空值时，在 `values` 中额外输出 `pressure_sea_level_hpa`（基于 ISA 公式的 QNH） |

所有返回的 `values` 数值均四舍五入保留两位小数。芯片原始补偿湿度本身也会被钳制在 `0`–`100` 范围内。

> 注意：`altitude_m` 的海平面气压换算独立于 `enabled`。只要配置了非空 `altitude_m`，就会输出 `pressure_sea_level_hpa`：当 `enabled: true` 时基于叠加 `pressure_offset` 后的本站气压计算；当 `enabled: false` 时不应用任何偏移量，基于原始本站气压计算。

**DHT11 的校准差异**：

- DHT11 的 `values` 只包含 `temperature_c` 和 `humidity_percent`（不带 `pressure_hpa`），输出同样四舍五入到两位小数（传感器原生分辨率通常为 1 °C / 1 %RH，部分新版兼容 0.1 步进）。
- `temp_offset`、`humidity_offset`、`rh_temp_compensation`、`enabled` 均正常生效；湿度计算同样先应用温度补偿再叠加 `humidity_offset` 并钳制在 `0`–`100`。
- DHT11 没有气压传感器，因此 `calibration` 中 `pressure_offset` 只能是默认的 `0.0`（写非零值报错），`altitude_m` 只能是 `null`（写数值报错）。通用模板里保留 `pressure_offset: 0.0` 和 `altitude_m: null` 是允许的。

### 配置优先级与合并规则

对应配置的总体优先级为：**显式 CLI 参数 > 配置文件 > 内置默认值**。

- **通用参数覆盖**：`--host`、`--port` 和 `--log-interval` 在显式给出时覆盖配置文件对应项。`--log-file` 在显式给出时覆盖 `logging.file`；省略时保留配置文件的 `logging.file`（包括 `null`），若仍无落盘路径再回退到校准文件中的 `log_file`。`--strict-startup` 可强制把 `strict_startup` 设为 `true`，但没有对应的 CLI 参数把配置文件中的 `strict_startup: true` 强制改回 `false`。
- **隐式默认传感器**：当配置中没有 `sensors` 数组时（包括未传 `--config`、普通配置文件缺少 `sensors` 或传入扁平校准文档），程序默认创建一个 BME280 传感器（`driver: "bme280"`、`id: "bme280"`、`interface: "i2c"`、`bus: 1`、`address: "0x77"`）；若显式指定 `--driver dht11`，则创建隐式 DHT11（`id` 默认为 `"dht11"`，`interface` 默认为 `"gpio"`）。此时以下单传感器 CLI 参数作用于该默认实例：
  - `--driver`、`--sensor-id`、`--bus`、`--address`、`--interface`、`--chip-select`、`--max-speed-hz`、`--spi-mode`、`--pin`、`--gpio-chip`
  - `--calibration-file`（导入扁平校准 JSON）
  - `--temp-offset`、`--pressure-offset`、`--humidity-offset`、`--altitude`、`--no-rh-temp-comp`、`--no-calibration`
- **隐式传感器的 SPI 参数约束**：使用 `--interface spi` 时，`bus` 未给出则默认为 `0`，`chip_select` 默认 `0`、`max_speed_hz` 默认 `1000000`、`spi_mode` 默认 `0`。`--interface spi` 与 `--address` 互斥（报 `ValueError`）；`--chip-select`、`--max-speed-hz`、`--spi-mode` 不能用于 I2C 或 GPIO（即不能与 `--interface i2c`/`--interface gpio` 一起用，也不能在不指定 `--interface spi` 时单独使用）。隐式默认传感器的 `interface` 只能通过 CLI `--interface` 指定，JSON 配置文件顶层的 `interface` 键不会映射到隐式默认传感器（请使用 `sensors` 数组配置接口）。
- **隐式传感器的 GPIO / DHT11 参数约束**：`--driver dht11` 时 `interface` 默认 `"gpio"`；`pin` 必填（`--pin`），`gpio_chip` 默认 `0`（可用 `--gpio-chip` 指定）。`--interface gpio` 与 `--address`、`--bus`、`--chip-select`、`--max-speed-hz`、`--spi-mode` 均互斥；`--pin` 和 `--gpio-chip` 只能用于 `gpio` 接口（例如不能与 BME280 搭配）。使用 `--driver dht11` 时也不能传非零 `--pressure-offset` 或 `--altitude`。扁平校准 JSON 文件若含非零 `pressure_offset` 或非空 `altitude_m`，作用于隐式 DHT11 时同样会被拒绝。
- **显式 `sensors` 数组冲突**：如果配置文件包含 `sensors`，再传入 `--driver`、`--sensor-id`、`--bus`、`--address`、`--interface`、`--chip-select`、`--max-speed-hz`、`--spi-mode`、`--pin`、`--gpio-chip`、`--temp-offset`、`--pressure-offset`、`--humidity-offset`、`--altitude`、`--no-rh-temp-comp` 或 `--no-calibration` 会被拒绝执行（`load_config` 抛出 `ValueError`，CLI 报错退出），以免误改多个传感器实例。请把这些设置写进各传感器的 JSON 配置项中。
- **`--calibration-file` 的特殊性**：它用于向隐式默认传感器导入扁平校准文件，可包含校准字段以及 `log_file` / `log_interval_seconds`，其他键会被拒绝。它与定义了 `sensors` 的配置文件一起使用时不会触发上述冲突，但其校准字段不会写入 `sensors` 中的实例（多传感器应为每个实例直接配置 `calibration`），仅 `log_file` / `log_interval_seconds` 仍按上述日志优先级作为回退值生效。此外，不能把一个扁平校准 `--config` 与 `--calibration-file` 同时使用，否则报错。
- **不隐式加载校准文件**：程序不会自动读取家目录或其他默认位置的校准 JSON，必须通过 `--config`、`--calibration-file` 或校准 CLI 参数显式指定。
- **扁平校准 JSON 作为 `--config`**：当 JSON 顶层没有 `sensors` 键，且至少包含一个校准字段或 `log_file` / `log_interval_seconds` 时，会被识别为扁平校准文档。它的校准字段会映射到默认传感器，`log_file` / `log_interval_seconds` 会映射到日志配置。此类文档不允许混入其他顶层键（包括 `server`、`logging` 配置节）；多传感器或完整配置请使用带 `sensors` 的标准结构。

### CLI 参数参考

以 `python3 -m sensor_nexus --help` 的输出为准。

| 参数 | 含义 |
|---|---|
| `--config PATH` | 从 `PATH` 加载 JSON 配置文件 |
| `--host HOST`、`--port PORT` | 覆盖 HTTP 绑定地址与端口（`0`–`65535`） |
| `--strict-startup` | 强制在传感器启动自检读取失败时中止启动 |
| `--driver {bme280,dht11}` | 隐式默认传感器的驱动（默认 `bme280`；选 `dht11` 时默认 `interface=gpio`、`id=dht11`；不可用于带 `sensors` 的配置） |
| `--sensor-id ID` | 隐式默认传感器的 `id`（默认 `bme280` 或 `dht11`；不可用于带 `sensors` 的配置） |
| `--bus N` | 隐式默认传感器的 I2C/SPI 总线号（I2C 默认 `1`，SPI 默认 `0`；不可与 GPIO 接口同用） |
| `--address ADDR` | 隐式默认传感器的 I2C 地址，支持十六进制（`0x76`）或十进制（`118`）；不可与 `--interface spi` 或 `--interface gpio` 同用 |
| `--interface {i2c,spi,gpio}` | 隐式默认传感器的接口（默认 `i2c`；`--driver dht11` 时默认 `gpio`；不可用于带 `sensors` 的配置） |
| `--chip-select N` | 隐式默认传感器的 SPI 片选号（默认 `0`，范围 `0`–`255`；需配合 `--interface spi`） |
| `--max-speed-hz HZ` | 隐式默认传感器的 SPI 时钟 Hz（默认 `1000000`，范围 `1`–`10000000`；需配合 `--interface spi`） |
| `--spi-mode MODE` | 隐式默认传感器的 SPI 模式，取 `0`（默认）或 `3`（需配合 `--interface spi`） |
| `--pin N` | DHT11 的 BCM GPIO 编号（gpiochip 线路偏移量，范围 `0`–`1023`；`--driver dht11` 时必填） |
| `--gpio-chip N` | DHT11 所在的 gpiochip 编号（默认 `0` 即 `/dev/gpiochip0`，范围 `0`–`1023`；仅 GPIO 接口可用） |
| `--calibration-file PATH` | 为隐式默认传感器导入扁平校准 JSON 文件 |
| `--temp-offset X`、`--pressure-offset X`、`--humidity-offset X` | 覆盖校准偏移量（作用于隐式默认传感器） |
| `--altitude METERS` | 设置 `altitude_m`（作用于隐式默认传感器） |
| `--no-rh-temp-comp` | 关闭基于温度偏移的湿度补偿（作用于隐式默认传感器） |
| `--no-calibration` | 将 `calibration.enabled` 设为 `false`（作用于隐式默认传感器）；若设置了 `altitude_m`，海平面气压仍会换算 |
| `--log-file PATH` | 把 JSONL 记录追加到 `PATH`（覆盖 `logging.file`） |
| `--log-interval SECONDS` | 覆盖 `logging.interval_seconds`（必须 `> 0`） |
| `--version` | 打印包版本并退出 |

### 配置故障排查示例

如果 systemd 反复重启服务，先查看日志：

```bash
journalctl -u sensor-nexus.service -n 100 --no-pager
systemctl status sensor-nexus.service --no-pager -l
```

常见启动报错及原因：

- `Error: invalid configuration: ...` —— JSON 语法错误、配置节含未知键、传感器 `id` 重复或非法、端口或地址越界、布尔字段类型不对、I2C/SPI/GPIO 专属参数混用（如 SPI 下写 `address` 或 `spi_mode: 1`、`gpio` 下写 `bus`、漏写 `pin`、DHT11 配置非零 `pressure_offset` 或 `altitude_m`），或单传感器 CLI 覆盖参数与 `sensors` 数组冲突。
- `Error: cannot start data logger: [Errno 13] Permission denied: ...` —— 运行服务的用户无权以追加模式打开配置的 `logging.file`。请修正文件/目录属主与权限，或把 `logging.file` 改到该用户可写的目录；`strict_startup: false` 不会跳过此检查。
- `Error: cannot bind HTTP server on ...: [Errno 98] Address already in use` —— 另一个进程（例如旧的服务实例或其他 Web 服务）已在监听该端口。安装脚本故意不会杀掉占用端口的进程。
- `Warning: sensor '...' not readable at startup: ...` —— 在 `strict_startup: false` 下启动仍会继续。I2C 请用 `i2cdetect -y <bus>` 检查总线并确认 `address` 与实际一致；SPI 请用 `ls -l /dev/spidev*` 确认设备节点存在，并核对 `bus`、`chip_select`、接线（MOSI/MISO/SCK/CSB）与 `spi_mode`，两种情况都要确认模块是 BME280（芯片 ID `0x60`）。DHT11 请用 `ls -l /dev/gpiochip*`、`gpiodetect`、`gpioinfo` 检查设备节点、权限与引脚占用，并核对 BCM `pin` 编号、DATA/GND/VCC 接线、外部上拉和 `gpio_chip` 是否选对。
- `cannot open SPI device /dev/spidev... (check that SPI is enabled and user has access)` —— SPI 未在 `raspi-config` 中启用（导致 `/dev/spidev*` 不存在）、`bus`/`chip_select` 对应的设备节点不存在，或当前用户没有访问权限（需加入 `spi` 组，见“非 root 运行权限”）。
- `smbus2 is not installed; ...`、`spidev is not installed; ...` 或 `gpiod (python3-libgpiod) is not installed; ...` —— 系统 Python 环境缺少对应硬件库。分别用 `sudo apt install python3-smbus2`、`sudo apt install python3-spidev` 或 `sudo apt install python3-libgpiod` 安装；非严格启动下进程仍会启动 HTTP，但读数接口返回 `503`，补齐依赖后下一次请求会自动重连重试。
- `unexpected chip ID ... on SPI bus ... chip select ...` —— SPI 线上读到的芯片 ID 不是 `0x60`（例如 `0x58` 是 BMP280）。常见原因：模块在板上把 CSB 拉死不支持 SPI、MOSI/MISO 接反或接错针脚、CSB 没接或 `chip_select` 与实际片选不符、SPI 模式/速率不匹配，或把 BMP280 误当 BME280 使用。
- DHT11 报 `Device or resource busy`（`Errno 16`）—— 对应 GPIO 已被其他进程或内核驱动占用。用 `gpioinfo` 查看线路 consumer；最常见原因是在 `/boot/firmware/config.txt`（或 `/boot/config.txt`）中配置过 `dtoverlay=dht11,gpiopin=...` 让内核 IIO 驱动占用了同一引脚。本驱动不需要该 overlay，请移除对应 `dtoverlay=dht11` 行并重启后再启动本服务；也要确认没有其他脚本或服务在同时使用同一 GPIO。
- DHT11 报 `timed out waiting for response edges`、`checksum mismatch`、`ambiguous bit high pulse` 或 `GPIO edge buffer overflow` —— 驱动内部已自动按最小间隔重试（默认最多 4 次），全部失败才会返回上述 `SensorError`（HTTP 为 `503`）。偶发一两次后自动恢复通常是 GPIO 边沿中断受系统调度抖动影响；持续失败请重点检查：DATA 是否接在配置的 BCM 引脚（不是物理针脚号）、是否有 4.7kΩ–10kΩ 上拉到 3.3V、DATA 是否被错误上拉到 5V 导致电平异常、连线是否过长或接触不良、供电是否稳定。

## HTTP API

所有 JSON 接口返回 `application/json; charset=utf-8`；Web 界面路由返回 HTML/CSS/JS。所有响应都带有以下公共响应头：

- `Content-Length: ...`（支持 HTTP/1.1 keep-alive 长连接）
- `Cache-Control: no-store`
- `Access-Control-Allow-Origin: *`
- `X-Content-Type-Options: nosniff`

服务基于 `ThreadingHTTPServer` 使用 HTTP/1.1。API 方法只有 `GET` 和 `OPTIONS`：路由匹配时忽略查询字符串，并容忍已知路径末尾多出的 `/`。

| 方法 | 路径 | 说明 | 状态码 |
|---|---|---|---|
| `GET` | `/api/v1/health` | 进程存活状态、版本与 HTTP 服务运行时长（不保证传感器一定可读） | `200` |
| `GET` | `/api/v1/sensors` | 列出已配置传感器及其硬件参数、校准参数和最近一次读取状态 | `200` |
| `GET` | `/api/v1/sensors/{id}` | 实时读取单个传感器 | `200`；`{id}` 未知为 `404`；读取失败为 `503` |
| `GET` | `/api/v1/readings` | 实时读取全部已配置传感器 | 全部或部分成功为 `200`（失败项在 `errors` 中）；全部失败为 `503` |
| `GET` | `/api/v1/history` | 从配置的 `logging.file` 读取历史 JSONL 记录（支持时间范围、传感器过滤与抽稀） | `200`；参数非法为 `400`；日志读取 I/O 错误为 `503` |
| `GET` | `/` | Web 仪表盘页面 HTML（静态资源位于 `/style.css`、`/app.js`） | `200`（HTML/CSS/JS） |
| `OPTIONS` | 任意路径 | CORS 预检，返回 `{}` 及 `Access-Control-Allow-Methods: GET, OPTIONS` | `200` |
| `GET` | 未匹配路径（如 `/index.html`、`/favicon.ico`、`/unknown`） | 未找到路径 | `404` |
| `POST`/`PUT`/`DELETE`/`PATCH` | 任意路径 | 方法不允许，带 `Allow: GET, OPTIONS` 响应头 | `405` |

### `GET /api/v1/health`

合成示例：

```json
{
  "status": "ok",
  "version": "0.1.0",
  "uptime_seconds": 12.345
}
```

### `GET /api/v1/sensors/{id}`

当 `altitude_m` 设为 `100.0` 时，合成读数示例如下：

```json
{
  "sensor": "bme280",
  "driver": "bme280",
  "timestamp": "2026-01-01T12:00:00+00:00",
  "values": {
    "temperature_c": 25.0,
    "pressure_hpa": 1013.25,
    "humidity_percent": 50.0,
    "pressure_sea_level_hpa": 1025.35
  }
}
```

- `timestamp` 为带本地时区偏移的 ISO 8601 时间字符串（精确到秒），在传感器读取完成后生成。
- 仅当 `altitude_m` 非空时才包含 `pressure_sea_level_hpa`。

DHT11 传感器的 `values` 只包含温度和湿度（合成示例）：

```json
{
  "sensor": "living_dht11",
  "driver": "dht11",
  "timestamp": "2026-01-01T12:00:00+00:00",
  "values": {
    "temperature_c": 25.0,
    "humidity_percent": 50.0
  }
}
```

读取失败（`503`）时，响应体类似：

```json
{
  "error": "failed to read sensor 'bme280': <reason>",
  "sensor": "bme280"
}
```

未知 `id` 返回 `404`，响应体形如 `{"error": "sensor '<id>' not found"}`；其他未匹配的 GET 路径返回 `{"error": "not found"}`。

### `GET /api/v1/readings`

部分成功的合成示例（一个传感器正常，一个传感器失败）：

```json
{
  "readings": [
    {
      "sensor": "indoor",
      "driver": "bme280",
      "timestamp": "2026-01-01T12:00:00+00:00",
      "values": {
        "temperature_c": 25.0,
        "pressure_hpa": 1013.25,
        "humidity_percent": 50.0
      }
    }
  ],
  "errors": [
    {
      "sensor": "outdoor",
      "error": "[Errno 121] Remote I/O error"
    }
  ]
}
```

### `GET /api/v1/sensors`

数组中每个元素的结构如下（状态字段反映最近一次读取尝试的结果）：

```json
{
  "sensors": [
    {
      "id": "bme280",
      "driver": "bme280",
      "log_enabled": true,
      "available": true,
      "last_error": null,
      "last_read_at": "2026-01-01T12:00:00+00:00",
      "interface": "i2c",
      "bus": 1,
      "address": "0x77",
      "calibration": {
        "enabled": true,
        "temp_offset": 0.0,
        "pressure_offset": 0.0,
        "humidity_offset": 0.0,
        "rh_temp_compensation": true,
        "altitude_m": null
      }
    }
  ]
}
```

SPI 传感器的硬件元数据字段形如 `"interface": "spi"`、`"bus": 0`、`"chip_select": 0`、`"max_speed_hz": 1000000`、`"spi_mode": 0`（不含 `address`）。DHT11（GPIO）传感器返回 `"interface": "gpio"`、`"gpio_chip": 0`、`"pin": 4`（不含 `bus` 与 `address`），其 `calibration` 中 `pressure_offset` 为 `0.0`、`altitude_m` 为 `null`。其余状态与 `calibration` 字段与上例相同。

状态字段语义：

- `available` 在最近一次读取尝试未记录错误时为 `true`。
- `last_error` 保存最近一次读取失败的异常信息；最近一次读取成功时为 `null`。
- `last_read_at` 是最后一次**成功**读取的时间戳；读取失败后会保留上一次成功的时间戳，若从未成功过则为 `null`。

### `GET /api/v1/history`

从服务端配置的 `logging.file`（JSONL 文件）读取历史记录。**接口只读取配置文件中的 `logging.file`，从不接受客户端传入的文件路径**，因此不能通过该接口读取服务器上的任意文件。未配置 `logging.file` 时返回 `200` 和 `"enabled": false`（空 `series`），不是错误。

支持的查询参数（全部可选）：

| 参数 | 类型与默认值 | 说明 |
|---|---|---|
| `sensor` | 字符串，默认不过滤 | 只返回指定传感器 `id` 的记录；省略时按传感器分组返回全部传感器 |
| `hours` | 浮点数，`24` | 相对时间窗口长度（小时），须 `> 0` 且 `<= 8784`（366 天）；窗口终点为 `end`（未指定时为当前时间） |
| `start` / `end` | ISO 8601 字符串或 epoch 秒数浮点，无默认值 | 显式起止时间（闭区间）；`start` 显式给出时优先于 `hours`，只给 `end` 而未给 `hours` 和 `start` 时默认往前推 24 小时。`start > end` 返回 `400` |
| `limit` | 整数，`1200` | 每个传感器返回的最大点数，范围 `1`–`10000`；超出时用 LTTB 算法按曲线形态抽稀，保持各物理量时间戳对齐且选取真实采样点 |

提示：在 curl 中拼接带时区偏移的 ISO 时间字符串时，请对 `+` 做 URL 编码（`%2B`），或使用 `Z` 后缀与 epoch 秒数避免编码问题。

合成响应示例：

```json
{
  "enabled": true,
  "interval_seconds": 300.0,
  "start": 1767265200.0,
  "end": 1767268800.0,
  "sensor": "bme280",
  "limit": 1200,
  "total_matched": 1,
  "returned": 1,
  "truncated": false,
  "series": {
    "bme280": [
      {
        "ts": 1767268800.0,
        "values": {
          "temperature_c": 25.0,
          "humidity_percent": 50.0,
          "pressure_hpa": 1013.25
        }
      }
    ]
  }
}
```

- `ts` 为 epoch 秒（浮点，UTC），`values` 只包含有限的数值字段；损坏的 JSON 行、缺少字段的行、`NaN`/`Infinity` 值都会被安全跳过。
- 扫描从文件末尾按块向前进行（默认最多扫描 64 MiB 或 20 万条匹配原始记录），大日志文件无需整体读入内存；若因扫描上限而未覆盖完整请求窗口，返回 `"truncated": true`。
- 同一传感器出现相同 `ts` 的多条记录时保留文件中靠后（较新写入）的一条；`series` 内各点按 `ts` 升序排列。

### `GET /`（Web 仪表盘）

根路径 `/` 直接返回单页仪表盘 HTML（`text/html; charset=utf-8`），静态资源位于 `/style.css` 与 `/app.js`。HTML 响应带严格的内容安全策略（`Content-Security-Policy`，仅允许同源脚本/样式与同源自请求、`data:` 图标，禁止内联脚本和内联样式）。除 `/`、`/style.css`、`/app.js` 这三个静态路径以及 `/api/v1/...` 接口外，其余 GET 路径（包括 `/api/v1/ui`、`/index.html`、`/unknown`、`/api/v2/readings`）一律返回 `404`。

## Web 仪表盘

浏览器访问 `http://<设备地址>:<端口>/` 即可打开（启动时 stderr 也会打印 `Web UI: http://.../`）。界面完全由服务端自身托管，**不需要外网访问 CDN、字体或图表库**，适合隔离的内网与树莓派环境。

### 当前读数

- 大号高对比数字与单位卡片（温度、湿度、气压，配置 `altitude_m` 后自动包含海平面气压；其他驱动数值字段也会自动生成卡片；DHT11 只显示温度和湿度两张卡片，首次读数返回前也不会显示气压占位卡片），卡片底部显示与上一次成功读数的差值。
- 顶部显示传感器下拉框（多传感器时切换后当前读数、实时曲线、历史曲线同步切换；每个传感器的实时曲线在页面内存中各自独立保留）、硬件/落盘信息（I2C 显示地址与 `I²C <bus>`，SPI 显示 `SPI <bus>.<chip_select>`，GPIO/DHT11 显示 `GPIO <gpio_chip>:<pin>`）、在线状态灯、最后更新时间和下次更新倒计时。
- 某次读取失败或网络中断时显示醒目的错误横幅，保留并标注“最后已知值”，不会把数字清空闪烁；传感器恢复后自动恢复在线状态。

### 实时变化曲线

- **默认每 5 秒更新一次**：通过 `/api/v1/readings` 轮询实时读数，在浏览器中累积成时间序列（仅保留在页面内存中，不写额外文件）。
- **间隔可调**：下拉框支持 `1`、`2`、`5`（默认）、`10`、`15`、`30`、`60`、`300` 秒；提供“暂停/继续”按钮与“立即刷新”（暂停时手动刷新仍可读取一次而不恢复自动轮询）。当 DHT11 的刷新间隔选为 `1` 秒或手动快速连续刷新时，驱动内部仍会按最小约 1.1 秒的采样间隔短暂等待后再测量，以保护传感器并保证每次返回新读数。
- **时间窗口可调**：`5分`（5 分钟）、`15分`（默认）、`30分`、`1小时`、`2小时`；可通过指标胶囊按钮单独显示/隐藏某个物理量曲线。
- 按指标拆分为独立 Y 轴的子图（避免 °C、%RH、hPa 量级差异压扁曲线），每张卡片显示当前值、最低/均值/最高；支持鼠标悬停、触屏滑动与键盘（方向键 / `Home` / `End` / `Esc`）查看精确时间与数值，断网或读数中断造成的长时间间隔不会用直线强行跨接连通。
- 浏览器标签页切到后台时自动停止轮询（减少 I2C 占用与耗电），切回前台时立即刷新一次。

### 历史曲线

- 数据直接读取服务端配置的 `logging.file`（JSONL 落盘日志），落盘间隔即 `logging.interval_seconds`（页面会显示该间隔和命中/返回点数）。
- **时间范围**：预设 `1 小时`、`6 小时`、`24 小时`（默认）、`7 天`、`30 天`，以及“自定义”起止时间选择器（含输入校验与行内错误提示）；支持“刷新历史”手动重读和“自动更新”开关（跟随实时轮询节奏并设最小间隔保护）。
- 点数较多时后端用 LTTB 抽稀并给出提示；日志过大触发扫描上限时提示缩小时间范围。
- 未设置 `logging.file` 时，历史区域显示清晰的引导说明和配置/命令行示例，实时读数与实时曲线照常可用。

### 中英文与浅色/深色主题

- 右上角 `中文 | EN` 切换界面所有文案、指标名称、图表标题与提示框语言；主题按钮在浅色、深色之间切换（深色下原生下拉框、日期选择框与滚动条也使用暗色样式）。
- 首次访问（无本地存储偏好）时：语言按浏览器语言是否以 `zh` 开头自动选择中文或英文，主题按系统 `prefers-color-scheme` 选择深色或浅色。
- 用户选择会保存在浏览器 `localStorage`（键前缀 `sensor-nexus.ui.`，含语言、主题、更新间隔、实时窗口、历史范围与选中传感器），刷新页面后保持；若浏览器禁用本地存储则自动退化为仅当前页面内生效。
- 配色针对文字对比度设计（满足 WCAG AA 4.5:1 对比度），并遵循 `prefers-reduced-motion` 减少动画偏好。

## 数据落盘格式（JSONL）

当 `logging.file` 设置为文件路径时：

1. `DataLogger.start()` 以追加模式打开文件（不存在则创建）。
2. 如果已有的非空文件末尾没有 `\n`，会先写入一个换行符，确保后续 JSON 对象各自独占一行。
3. 后台线程启动后立即写入第一轮记录，然后等待 `interval_seconds` 再重复执行。调度使用单调时钟以避免累计漂移；如果执行落后于计划，下一次运行会相对于当前时间重新安排。
4. 每个读取成功且 `log_enabled: true` 的传感器每次输出一行紧凑 JSON，结构与 `GET /api/v1/sensors/{id}` 的返回对象一致：

   ```json
   {"sensor": "bme280", "driver": "bme280", "timestamp": "2026-01-01T12:00:00+00:00", "values": {"temperature_c": 25.0, "pressure_hpa": 1013.25, "humidity_percent": 50.0}}
   ```

5. 周期落盘中某个传感器读取失败时，会向 stderr 打印错误，其他传感器仍照常写入。文件写入异常也会被后台循环捕获并记录到 stderr，并在下一周期继续尝试。DHT11 的落盘记录与 HTTP 读数结构相同，`values` 仅含 `temperature_c` 和 `humidity_percent`，历史接口与历史曲线会按各传感器自身的指标键正常展示。

运行注意事项：

- 落盘器在进程整个生命周期内保持文件句柄打开。如果外部工具通过重命名文件来轮转日志，之后需要重启 `sensor-nexus`（或使用 `copytruncate` 这类在原 inode 上继续写入的方式），否则进程会继续写入已改名的旧 inode。
- 默认 systemd 单元设置了 `PrivateTmp=true`，服务拥有私有的 `/tmp` 命名空间。在 systemd 下请避免把 `/tmp/...` 用作持久化日志目录（快速开始中的 `/tmp` 示例面向前台手动运行），改用 `/var/log/sensor-nexus/` 这类专用目录，并确保服务用户对其有写权限。

## 在树莓派上部署（systemd）

以下命令在目标树莓派上执行。部署过程绝不会自动停止或替换占用 HTTP 端口的无关进程。

### 方式一：使用安装脚本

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
2. 将 `sensor_nexus/` 安装到 `/opt/sensor-nexus/`（替换 `/opt/sensor-nexus/sensor_nexus` 并清理 `__pycache__` 目录），如果源码中存在 `README.md` 也一并复制过去。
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

### 方式二：手动部署

```bash
sudo mkdir -p /opt/sensor-nexus /etc/sensor-nexus
sudo cp -r sensor_nexus README.md /opt/sensor-nexus/
# 仅首次部署执行；已有调好的配置时请省略下一行：
sudo cp config.example.json /etc/sensor-nexus/config.json
sudoedit /etc/sensor-nexus/config.json
sudo cp deploy/sensor-nexus.service /etc/systemd/system/sensor-nexus.service
sudo systemctl daemon-reload
sudo systemctl enable --now sensor-nexus
```

手动部署同样需要先在系统 Python 环境中安装好 `python3-smbus2`（使用 SPI 时还需安装 `python3-spidev` 并在 `raspi-config` 中开启 SPI；使用 DHT11 时还需安装 `python3-libgpiod`，无需开启 I2C/SPI）。

### 默认 systemd 单元行为

`deploy/sensor-nexus.service` 设置了：

- `WorkingDirectory=/opt/sensor-nexus`
- `ExecStart=/usr/bin/python3 -m sensor_nexus --config /etc/sensor-nexus/config.json`
- `User=root`、`Group=root`
- `Restart=always`、`RestartSec=5`
- 安全加固选项 `NoNewPrivileges=true`、`PrivateTmp=true` 和 `ProtectHome=true`

由于 `Restart=always` 在干净或非干净退出后都会重启服务，而 `RestartSec=5` 每次等待 5 秒，任何持续存在的启动错误（权限不足、端口冲突、配置非法或 `strict_startup: true` 下传感器读取失败）都会在 `systemctl status` 中显示为 `activating (auto-restart)`，且 `Result: exit-code`。

### 以非 root 用户运行

以 `root` 运行可以省去额外的权限配置，但也支持使用普通用户或专用服务账号运行。推荐使用 systemd drop-in，避免 `install.sh` 重新复制单元文件时覆盖你的改动：

1. 把目标用户加入所需接口的组（I2C 用 `i2c` 组，SPI 用 `spi` 组，GPIO/DHT11 用 `gpio` 组），并确认 `/dev/i2c-1`、`/dev/spidev0.0` 或 `/dev/gpiochip0`（你实际配置的设备节点）对相应组可访问：

   ```bash
   sudo usermod -aG i2c,spi,gpio <user>   # 只用部分接口时只保留对应组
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

   - `SupplementaryGroups` 确保服务无需交互式登录会话也能访问设备节点：`i2c` 对应 `/dev/i2c-*`，`spi` 对应 `/dev/spidev*`，`gpio` 对应 `/dev/gpiochip*`；只用其中一种或两种接口时只保留对应组即可。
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

## 本地测试与开发

测试套件使用 Python 内置的 `unittest` 和内存模拟的 `SMBus` / `SpiDev` / `gpiod`（v1 与 v2 绑定）对象及合成脉冲时间戳，既不需要 `smbus2`、`spidev`、`gpiod`，也不需要真实 I2C、SPI、GPIO 硬件。由于包含子进程和超时测试，完整测试大约需要 5–15 秒。

请在仓库根目录执行命令（测试以包形式导入 `tests.fake_smbus` 等辅助模块）：

```bash
# 完整测试套件
python3 -m unittest discover -v

# 单个测试模块
python3 -m unittest tests.test_bme280 -v
python3 -m unittest tests.test_dht11 -v

# 单个测试方法
python3 -m unittest tests.test_bme280.BME280DriverTests.test_chip_id_mismatch_raises_and_closes_bus

# 免安装查看 CLI 帮助
python3 -m sensor_nexus --help

# 在本地随机端口启动（无硬件时默认非严格启动仍会启动 HTTP，读数接口返回 503）
python3 -m sensor_nexus --host 127.0.0.1 --port 0
```

测试覆盖范围包括：BME280 寄存器初始化顺序（每个 forced 周期先写 `CTRL_HUM` 再写 `CTRL_MEAS`）、校准寄存器解析与符号扩展、Bosch 参考补偿向量（ADC `519888` → `25.08°C`）、forced 模式时序与超时、I2C 断线重连重试、SPI 控制字节读写位与突发长度（命令字节后紧跟数据、无额外 dummy 字节）、SPI 首次 dummy 读切换接口与芯片 ID 校验、SPI 模式/速率/片选参数校验与 SPI 断线重连、I2C/SPI 配置字段互斥与 CLI 覆盖/冲突规则、DHT11 帧解码（小数位、负温编码、前导沿缺失、抖动、校验和/越界/模糊脉宽拒绝）、DHT11 `gpiod` 1.6 与 2.x 适配器行为（背靠背重请求、事件等待后才读取、行配置重配、上拉失败降级、`line_seqno` 溢出检测、资源释放幂等）、最小采样间隔与重试节奏、DHT11 配置与 GPIO 字段互斥、部分物理量 `Calibration.apply`、Magnus 湿度补偿与海平面气压公式、JSONL 追加与单传感器异常隔离、REST 路由/状态码/响应头、Web 静态资源与严格 CSP/内容长度 keep-alive、非 `/api/v1/` 路径保持 404、历史日志倒序分块读取/损坏行跳过/抽稀/截断标志、中英文案键一致性，以及严格/非严格启动与 SIGTERM 清理。

仓库未配置 pytest、linter、格式化工具、类型检查器、Makefile 或 CI 工作流，请直接使用 `unittest`。

## 扩展新传感器

1. 在 `sensor_nexus/sensors/` 下新建模块，继承 `sensor_nexus/sensors/base.py` 中的 `Sensor`。
2. 设置类属性 `driver`（例如 `driver = "my_sensor"`），并实现：
   - `_read_values(self) -> dict[str, float]`：执行一次新的测量，只返回校准后的物理量字段（**不要**包含 `timestamp`；`Sensor.read()` 会把它封装为 `{sensor, driver, timestamp, values}`）。按驱动需要应用校准。
   - `_describe_hardware(self) -> dict`：返回静态硬件元数据，例如 `bus` 和 `address`。该方法在持有 `self._lock` 时被调用，**不得执行 I/O**，也不得再次获取同一把不可重入锁。
   - 可选重写 `close(self)` 释放底层资源（基类默认是空实现且不自动加锁；如需加锁请注意 `self._lock` 不可重入），并可重写 `_describe_calibration(self) -> dict` 以在 `GET /api/v1/sensors` 中提供校准元数据。
3. 在 `sensor_nexus/sensors/__init__.py` 的 `DRIVERS` 中注册类或工厂可调用对象。`create_sensor` 会以 `driver(cfg, **非 None 的工厂参数)` 形式调用它（从 `bus_factory`、`spi_factory`、`gpio_factory` 中筛选非 `None` 的参数传入）；`SensorConfig` 会自动校验 `driver in DRIVERS`。如需支持新接口类型或驱动专属顶层配置键（如 DHT11 的 `pin`、`gpio_chip`），还需同步更新 `config.py` 中的允许键集合、接口/字段互斥与参数校验，并更新 CLI 与 `sensors` 冲突检查。
4. 遵守以下项目约束：
   - 不要在模块顶层导入 `smbus2`、`spidev`、`gpiod` 等第三方硬件库。应在默认工厂函数内延迟导入，并支持依赖注入（例如 `bus_factory`、`spi_factory`、`gpio_factory` 参数），使测试无需硬件库或真实硬件也能运行。
   - 在 `sensor_nexus/sensors/` 内仅在 `if TYPE_CHECKING:` 下导入 `SensorConfig`。`sensor_nexus/config.py` 在运行时从 `sensor_nexus.sensors` 导入 `DRIVERS`，运行时反向导入 `SensorConfig` 会造成循环导入。
   - 注意 `_read_values` 和 `_describe_hardware` 都是在持有 `self._lock` 的情况下被调用的。
5. 使用模拟总线/模拟 GPIO 添加单元测试。若新传感器没有气压等物理量，确保其校准逻辑与 `Calibration.apply()` 一致，只返回该驱动实际输出的物理量键。

## 项目约定与实现要点

- Web 界面直接挂在根路径 `/`（静态资源为 `/style.css`、`/app.js`），JSON 数据与历史接口为 `/api/v1/...` 路由；其他未匹配的 GET 路径返回 `404`，`POST`/`PUT`/`DELETE`/`PATCH` 返回 `405`。
- 除访问硬件所需的延迟导入 `smbus2`（I2C）、`spidev`（SPI）与 `gpiod`（GPIO）外，运行时依赖保持纯标准库（`pyproject.toml` 中 `dependencies = []`）；Web 前端也是纯原生 HTML/CSS/JS，不引用任何外部脚本、样式、字体或图表 CDN。
- DHT11 使用 `python3-libgpiod`：自动识别 1.6.x 与 2.x API；v1 后端不可对事件请求调用 `set_direction_*`，必须在释放线路后背靠背立即以 `LINE_REQ_EV_BOTH_EDGES` 重新请求，且每次读取前先 `event_wait`；解码以约 80 µs 响应高脉冲为同步基准，容忍首下降沿缺失。DHT11 只输出 `temperature_c` 与 `humidity_percent`，且相邻两次启动信号间隔不小于约 1.1 s。
- `Calibration.apply()` 只返回输入 `raw` 中实际存在的物理量键值（DHT11 不含 `pressure_hpa` 与 `pressure_sea_level_hpa`）；`Sensor.read()` 负责加上 `sensor`、`driver` 和 `timestamp` 封装。
- BME280 forced 模式每个周期都先写 `CTRL_HUM` 再写 `CTRL_MEAS`；I/O 异常时关闭并重新打开总线重试一次，再失败则抛出 `SensorError`（I2C 与 SPI 行为一致）。
- BME280 SPI 协议要点：写寄存器发送 `[reg & 0x7F, value]`；读寄存器单次 `xfer2([reg | 0x80] + [0x00] * n)` 并在一次片选拉低内完成，返回列表的第 `0` 字节是发送命令期间读到的无效字节、有效数据为 `resp[1:]`（BME280 在命令字节后**没有**额外 dummy 字节，这一点与 BMP3xx 不同）；每次 `xfer2` 之间片选释放拉高。打开 SPI 后先设好 `mode`/`max_speed_hz`/`bits_per_word = 8`，做一次 `CHIP_ID` dummy 读把芯片从默认 I2C 模式切到 SPI 模式，再读取并校验 `CHIP_ID == 0x60`。

- `DataLogger.start()` 在后台线程启动后立即记录一次，之后每隔 `interval_seconds` 记录；`record_once()` 使用 `_write_lock` 串行化写入。
- SIGTERM 信号处理器在主线程抛出 `KeyboardInterrupt`，让 `serve_forever()` 正常退出并进入 `finally` 清理（停止落盘器、关闭 HTTP 服务、关闭传感器），避免在主线程信号处理器中调用 `server.shutdown()` 造成死锁。
- 版本号同时位于 `pyproject.toml`（`project.version`）和 `sensor_nexus/__init__.py`（`__version__`）中，发布新版本时必须一起更新。
