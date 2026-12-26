# 传感器中枢 (sensor-nexus)

中文 | [English](README-en.md)

运行在树莓派等 Linux 设备上的轻量级传感器 Web API 服务。使用 **Python 标准库 HTTP 服务 + `smbus2`**，无需 pip 安装 Web 框架或创建 venv，适合在 Raspberry Pi OS 上直接运行。

当前支持 **BME280**（温度、气压、相对湿度，I2C 接口），代码按多传感器插件架构组织，后续可接入其他传感器。

## 功能特性

- **BME280 驱动**：forced 模式按需实时测量、芯片 ID（`0x60`）校验、Bosch 官方浮点补偿公式、I2C 异常自动关闭总线并重连重试、线程安全互斥访问。
- **校准补偿**：温/湿/压偏移量、基于 Magnus 公式（水蒸气分压不变）的湿度温度补偿、按海拔换算海平面气压（QNH）。
- **多传感器实例**：可同时配置多个 BME280（例如不同 I2C 地址或不同总线），每个实例有独立的 `id` 和校准参数。
- **统一 REST API**：提供 `/api/v1/...` 接口结构，返回 JSON，默认开启 CORS（`Access-Control-Allow-Origin: *`）和 `Cache-Control: no-store`。
- **定时落盘**：后台线程按固定间隔把读数追加为 JSON Lines（JSONL），单个传感器故障不影响其他传感器记录。
- **灵活运行方式**：支持免安装直接运行，也提供 systemd 单元模板和安装脚本。

## 目录结构

```text
sensor-nexus/
├── sensor_nexus/            # Python 包（可直接 python3 -m sensor_nexus 运行）
│   ├── cli.py               # 命令行参数、启动与优雅退出
│   ├── config.py            # JSON 配置与 CLI 覆盖、参数校验、扁平校准文件导入
│   ├── calibration.py       # 偏移校准、Magnus 湿度温补、ISA 海平面气压公式
│   ├── http_server.py       # ThreadingHTTPServer 与 REST 路由
│   ├── datalogger.py        # 后台周期 JSONL 落盘
│   └── sensors/
│       ├── base.py          # 传感器抽象基类与统一输出封装
│       ├── bme280.py        # BME280 I2C 驱动与补偿计算
│       └── __init__.py      # 驱动注册表 DRIVERS
├── deploy/
│   ├── sensor-nexus.service # systemd 单元模板
│   └── install.sh           # 在目标树莓派上执行的安装脚本
├── tests/                   # 标准库 unittest 测试（含模拟 I2C 芯片，无需真实硬件）
├── config.example.json      # 示例配置
└── pyproject.toml
```

## 硬件与系统准备（树莓派）

1. **接线（I2C，默认 3.3V）**：

   | BME280 引脚 | 树莓派物理引脚 | 说明 |
   |---|---|---|
   | VCC / VIN | Pin 1（3.3V） | 若模块为 5V 耐压带稳压板也可按模块说明接 Pin 2 |
   | GND | Pin 6（GND） | 地 |
   | SDA | Pin 3（GPIO2 / SDA1） | I2C 数据 |
   | SCL | Pin 5（GPIO3 / SCL1） | I2C 时钟 |
   | SDO | 悬空/接高为 `0x77`，接地为 `0x76` | 决定 I2C 地址 |

2. **开启 I2C 并安装依赖**（Raspberry Pi OS）：

   ```bash
   sudo raspi-config   # Interface Options -> I2C -> Enable
   sudo apt update
   sudo apt install -y python3-smbus2 i2c-tools
   i2cdetect -y 1      # 应能看到 77 或 76 地址
   ```

   若希望以非 root 用户运行服务，把该用户加入 `i2c` 组（重新登录后生效）：

   ```bash
   sudo usermod -aG i2c "$USER"
   ```

## 快速开始

以下命令都在项目根目录执行（免安装，直接通过 `python3 -m sensor_nexus` 运行；要求 Python >= 3.10，树莓派自带版本满足）。

### 1. 默认参数直接运行（bus 1、地址 0x77、端口 8000）

```bash
python3 -m sensor_nexus
```

### 2. 命令行指定参数或导入扁平校准 JSON

支持通过 `--calibration-file` 导入包含校准字段的扁平 JSON 文件：

```bash
python3 -m sensor_nexus \
  --host 0.0.0.0 --port 8000 \
  --bus 1 --address 0x77 \
  --calibration-file /tmp/calibration.json \
  --log-file ~/data.jsonl --log-interval 300
```

如果校准文件里还包含 `log_file` 或 `log_interval_seconds`，`log_file` 在未显式传 `--log-file` 时生效，`log_interval_seconds` 在未显式传 `--log-interval` 时生效。

### 3. 使用 JSON 配置文件（推荐用于多传感器或 systemd 部署）

```bash
cp config.example.json config.json
# 编辑 config.json 后：
python3 -m sensor_nexus --config config.json
```

## 配置说明

完整示例见 `config.example.json`：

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

### `server` 字段

| 字段 | 默认值 | 说明 |
|---|---|---|
| `host` | `"0.0.0.0"` | HTTP 监听地址 |
| `port` | `8000` | HTTP 监听端口（0–65535，0 表示随机端口，常用于测试） |
| `strict_startup` | `false` | 为 `true` 时启动自检任一传感器读取失败即退出（exit 1）；为 `false` 时即使传感器暂不可读也正常启动 HTTP，传感器读数接口返回 503，后续每次请求自动重试连接 |

### `logging` 字段

| 字段 | 默认值 | 说明 |
|---|---|---|
| `file` | `null` | JSONL 落盘路径；为 `null` 时不落盘 |
| `interval_seconds` | `300` | 落盘间隔秒数，必须大于 0 |

### `sensors` 数组元素

| 字段 | 默认值 | 说明 |
|---|---|---|
| `id` | 必填 | 传感器实例名，只允许字母、数字、`_`、`-`，不可重复 |
| `driver` | `"bme280"` | 驱动名，目前支持 `"bme280"` |
| `bus` | `1` | I2C 总线号 |
| `address` | `"0x77"` | I2C 地址，支持 `"0x76"`/`"0x77"` 或十进制整数（范围 `0x03`–`0x77`） |
| `log_enabled` | `true` | 是否参与全局 `logging.file` 定时落盘 |
| `calibration` | 见下 | 该实例独立的校准参数 |

### `calibration` 字段

| 字段 | 默认值 | 说明 |
|---|---|---|
| `enabled` | `true` | 是否应用温/湿/压偏移量和湿度温度补偿 |
| `temp_offset` | `0.0` | 温度偏移量（°C），`显示温度 = 原始温度 + temp_offset` |
| `pressure_offset` | `0.0` | 本站气压偏移量（hPa） |
| `humidity_offset` | `0.0` | 湿度偏移量（%RH），在温度补偿之后叠加，结果钳制在 0–100 |
| `rh_temp_compensation` | `true` | 当 `temp_offset != 0` 时按水蒸气分压不变修正相对湿度 |
| `altitude_m` | `null` | 测点海拔（米）；设置后额外输出 `pressure_sea_level_hpa`（海平面气压） |

> 注意：`altitude_m` 的海平面气压换算独立于 `enabled`。即使 `enabled: false` 关闭偏移校准，只要配置了 `altitude_m`，仍会基于未叠加压力偏移的本站气压输出 `pressure_sea_level_hpa`。

### 配置优先级与合并规则

- 总优先级：**显式 CLI 参数 > 配置文件 > 默认值**（如 `--host`、`--port`、`--strict-startup`、`--log-file`、`--log-interval` 覆盖配置文件对应项）。
- 当配置文件中**没有** `sensors` 数组时，程序自动创建一个默认 BME280 传感器（`id` 默认 `bme280`），此时可用单传感器 CLI 参数覆盖：
  - `--sensor-id`、`--bus`、`--address`
  - `--calibration-file`（导入扁平校准 JSON）
  - `--temp-offset`、`--pressure-offset`、`--humidity-offset`、`--altitude`、`--no-rh-temp-comp`、`--no-calibration`
- 当配置文件中**已有** `sensors` 数组时，上述单传感器参数（`--bus` 等）会与配置文件冲突并被拒绝执行，以避免误改多个传感器实例。
- **不会隐式加载校准文件**：程序不会自动读取家目录下的校准 JSON，需要通过 `--config` 或 `--calibration-file` 显式指定路径。
- 如果把扁平校准 JSON（无 `sensors` 键且包含 `temp_offset` 等校准字段或 `log_file`/`log_interval_seconds`）直接传给 `--config`，程序也会自动识别并加载到默认传感器；不要将顶层校准字段与 `server`、`logging` 配置节混写。

## HTTP API

所有接口均为 JSON 响应（`Content-Type: application/json; charset=utf-8`），带 `Cache-Control: no-store` 与 `Access-Control-Allow-Origin: *`。

### 端点列表

| 方法 | 路径 | 说明 | 成功/失败状态码 |
|---|---|---|---|
| GET | `/api/v1/health` | 进程存活检查（不代表传感器一定可读） | 200 |
| GET | `/api/v1/sensors` | 列出全部已配置传感器、硬件参数、校准参数和最近可用状态 | 200 |
| GET | `/api/v1/sensors/{id}` | 实时读取单个传感器 | 200；未知 `id` 404；读取失败 503 |
| GET | `/api/v1/readings` | 一次读取全部传感器 | 全部成功或部分成功 200；全部失败 503 |
| OPTIONS | 任意路径 | CORS 预检支持 | 200 |
| 其他 | 未匹配的 GET 路径或非 GET 方法 | 未匹配的 GET 路径返回 404；POST/PUT/DELETE/PATCH 返回 405（带 `Allow` 头） | 404 / 405 |

### 响应示例

`GET /api/v1/health`：

```json
{
  "status": "ok",
  "version": "0.1.0",
  "uptime_seconds": 12.345
}
```

`GET /api/v1/sensors/bme280`：

```json
{
  "sensor": "bme280",
  "driver": "bme280",
  "timestamp": "2026-12-26T18:30:00+08:00",
  "values": {
    "temperature_c": 25.0,
    "pressure_hpa": 1013.25,
    "humidity_percent": 50.0,
    "pressure_sea_level_hpa": 1025.35
  }
}
```

- `timestamp` 为带本地时区偏移的 ISO 8601 时间（精确到秒），在 I2C 读取完成后生成。
- 读取失败（503）或路径不存在（404）时返回：

```json
{"error": "failed to read sensor 'bme280': ...", "sensor": "bme280"}
```

`GET /api/v1/readings`（部分成功示例）：

```json
{
  "readings": [
    {
      "sensor": "indoor",
      "driver": "bme280",
      "timestamp": "2026-12-26T18:30:00+08:00",
      "values": {"temperature_c": 25.1, "pressure_hpa": 1025.3, "humidity_percent": 40.2}
    }
  ],
  "errors": [
    {"sensor": "outdoor", "error": "[Errno 121] Remote I/O error"}
  ]
}
```

`GET /api/v1/sensors` 返回数组元素示例（`available` 和 `last_error` 反映最近一次读取结果）：

```json
{
  "sensors": [
    {
      "id": "bme280",
      "driver": "bme280",
      "log_enabled": true,
      "available": true,
      "last_error": null,
      "last_read_at": "2026-12-26T18:30:00+08:00",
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

## 数据落盘格式（JSONL）

当设置了 `logging.file` 时：

- 服务启动后立即记录一轮，之后按 `interval_seconds` 周期记录（单调时钟调度，避免漂移）。
- **每个可读且 `log_enabled: true` 的传感器每次写一行 JSON**，单行内容就是该传感器 `GET /api/v1/sensors/{id}` 返回的对象，例如：

  ```json
  {"sensor": "bme280", "driver": "bme280", "timestamp": "2026-12-26T18:30:00+08:00", "values": {"temperature_c": 25.0, "pressure_hpa": 1013.25, "humidity_percent": 50.0}}
  ```

- 如果文件已存在且末尾没有换行符，启动时会自动补一个换行再追加。
- 某个传感器读取失败只在 stderr（journald）记录错误，不影响其他传感器写入。

## 在树莓派上部署（systemd）

以下操作在目标树莓派上执行（由你自己决定何时部署；**不会自动停止或替换其他进程**）。

### 方式一：使用安装脚本

把项目拷贝到树莓派（例如在 Mac 上执行 `rsync -av --exclude '__pycache__' ./ pi@树莓派地址:~/sensor-nexus/`），然后在树莓派上：

```bash
cd ~/sensor-nexus
sudo ./deploy/install.sh
```

脚本行为：

- 自动检查并通过 apt 安装 `python3-smbus2`（如缺失）。
- 将代码安装到 `/opt/sensor-nexus`。
- 将默认配置写到 `/etc/sensor-nexus/config.json`（**若已存在则保留不覆盖**）。
- 安装并 `enable` systemd 服务 `sensor-nexus.service`（默认不立即启动）。
- 如果发现目标端口已被其他进程占用，会打印警告但**不会杀掉对方进程**。

确认配置无误、且目标端口未被其他进程占用后，启动并检查：

```bash
sudo systemctl start sensor-nexus
systemctl status sensor-nexus --no-pager
journalctl -u sensor-nexus -f
curl -s http://127.0.0.1:8000/api/v1/health | jq .
curl -s http://127.0.0.1:8000/api/v1/sensors/bme280 | jq .
```

也可以直接执行 `sudo ./deploy/install.sh --start` 一步安装并启动。

### 方式二：手动部署

```bash
sudo mkdir -p /opt/sensor-nexus /etc/sensor-nexus
sudo cp -r sensor_nexus README.md /opt/sensor-nexus/
sudo cp config.example.json /etc/sensor-nexus/config.json   # 首次部署时
sudoedit /etc/sensor-nexus/config.json
sudo cp deploy/sensor-nexus.service /etc/systemd/system/sensor-nexus.service
sudo systemctl daemon-reload
sudo systemctl enable --now sensor-nexus
```

### 以非 root 用户运行

`deploy/sensor-nexus.service` 默认以 `root` 运行（省去 I2C 权限配置）。若希望以普通用户运行：

1. 执行 `sudo usermod -aG i2c <用户名>`（确保 `/dev/i2c-1` 属组为 `i2c` 且权限为 `0660`）。
2. 若落盘文件在普通用户目录下，修改 unit 里的 `ProtectHome=true` 为 `false`（或去掉该行），确保进程有写权限。
3. 修改 unit 中：
   ```ini
   User=<用户名>
   Group=<用户名>
   SupplementaryGroups=i2c
   ```
4. `sudo systemctl daemon-reload && sudo systemctl restart sensor-nexus`。

## 本地测试与开发

测试使用 Python 内置 `unittest` 和内存模拟 `SMBus`，**不需要 `smbus2`、不需要 pytest、不需要真实传感器**，在 Mac 或 PC 上即可运行：

```bash
python3 -m unittest discover -v
```

覆盖范围包括：BME280 寄存器初始化顺序、校准参数解析与符号扩展、Bosch 参考补偿值（ADC `519888` → `25.08°C`）、forced 模式时序与超时、I2C 断线重连、Magnus 湿度补偿与海平面气压公式、多传感器配置合并与冲突校验、JSONL 落盘与异常隔离、REST 路由与状态码、CLI 严格/非严格启动与 SIGTERM 优雅退出。

### 扩展新传感器

1. 在 `sensor_nexus/sensors/` 新建模块，继承 `sensor_nexus.sensors.base.Sensor`。
2. 设置类属性 `driver = "你的驱动名"`，实现 `_read_values()`（返回物理量字典，持有 `self._lock` 调用）和 `_describe_hardware()`。
3. 在 `sensor_nexus/sensors/__init__.py` 的 `DRIVERS` 字典中注册，并在 `config.py` 校验允许的驱动名中自动生效（`SensorConfig` 会检查 `driver in DRIVERS`）。
4. 为驱动添加基于 mock 总线的单元测试。
