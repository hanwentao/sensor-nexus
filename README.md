# 传感器中枢 (sensor-nexus)

中文 | [English](README-en.md)

运行在树莓派等 Linux 设备上的轻量级传感器 Web API 服务。服务基于 **Python 标准库 HTTP 服务 + `smbus2`**，无需 Web 框架或虚拟环境，要求 Python >= 3.10，可直接使用 Raspberry Pi OS 自带的系统 Python 运行。除访问 I2C 硬件所需的 `smbus2` 外，运行时代码仅依赖 Python 标准库（`pyproject.toml` 中 `dependencies = []`），且 `smbus2` 在首次打开 BME280 总线时才延迟导入。

当前支持 **Bosch BME280**（温度、气压、相对湿度，I2C 接口，`driver: "bme280"`）。驱动会校验芯片 ID（`0x60`），因此不会接受 BMP280 或其他 I2C 设备。代码按驱动插件架构组织，便于后续接入其他传感器。

## 功能特性

- **BME280 驱动**：forced 模式按需实时测量、芯片 ID（`0x60`）校验、Bosch 官方浮点补偿公式，采用 2x 温度、16x 气压、1x 湿度过采样与 IIR 滤波系数 16。发生 I/O、运行时或超时异常时自动关闭总线、重新打开并重试一次，仍失败则抛出 `SensorError`；访问由互斥锁保护，支持多线程 HTTP 请求。
- **校准与环境换算**：温度、气压、湿度偏移量；基于 Magnus 公式（保持水蒸气分压不变）的温度偏移湿度补偿；基于 ISA 公式按海拔换算海平面气压（QNH）。
- **多传感器实例**：可同时配置多个 BME280（位于不同 I2C 总线或地址），每个实例有独立的 `id`、校准参数、`log_enabled` 开关和 `options` 字典。
- **统一 JSON REST API**：提供 `/api/v1/...` 版本化路由，使用 HTTP/1.1 与 `Content-Length`，返回 `Content-Type: application/json; charset=utf-8`，默认开启 CORS（`Access-Control-Allow-Origin: *`）和 `Cache-Control: no-store`。未匹配的 GET 路径返回 404，`POST`/`PUT`/`DELETE`/`PATCH` 返回 405。
- **定时 JSONL 落盘**：后台线程按固定间隔把读数追加为 JSON Lines（JSONL），启动后立即记录首轮。单个传感器读取失败只向 stderr（systemd 下进入 journald）记录错误，不影响其他传感器写入。
- **灵活运行与配置导入**：支持免安装直接运行，也提供 systemd 单元模板和安装脚本；支持通过 `--config` 或 `--calibration-file` 导入扁平校准 JSON 文件。

## 目录结构

```text
sensor-nexus/
├── sensor_nexus/               # Python 包（可直接用 python3 -m sensor_nexus 运行）
│   ├── cli.py                  # CLI 参数、启动自检、信号处理与优雅退出
│   ├── config.py               # JSON 配置加载、CLI 合并、参数校验与扁平校准导入
│   ├── calibration.py          # 偏移量、Magnus 湿度温补与 ISA 海平面气压换算
│   ├── http_server.py          # ThreadingHTTPServer 与 REST 请求处理器
│   ├── datalogger.py           # 后台周期 JSONL 落盘器
│   └── sensors/
│       ├── base.py             # Sensor 抽象基类、SensorError 与统一读数/状态封装
│       ├── bme280.py           # BME280 I2C 驱动与补偿计算
│       └── __init__.py         # 驱动注册表 DRIVERS 与 create_sensor 工厂
├── deploy/
│   ├── sensor-nexus.service    # systemd 单元模板
│   └── install.sh              # 在目标树莓派上运行的安装脚本
├── tests/                      # 标准库 unittest 测试（含内存模拟 SMBus）
├── config.example.json         # 示例 JSON 配置
└── pyproject.toml              # 包元数据（要求 Python >= 3.10）
```

## 硬件与系统准备（树莓派）

### 1. 接线（I2C，3.3V 电平）

| BME280 引脚 | 树莓派物理引脚 | 说明 |
|---|---|---|
| VCC / VIN | Pin 1（3.3V） | 若模块为 5V 耐压且自带稳压器，也可按模块规格书接 Pin 2（5V） |
| GND | Pin 6（GND） | 地 |
| SDA | Pin 3（GPIO2 / SDA1） | I2C 数据 |
| SCL | Pin 5（GPIO3 / SCL1） | I2C 时钟 |
| SDO | 悬空或接高为 `0x77`，接地为 `0x76` | 在大多数模块上决定 I2C 从机地址，请以转接板丝印为准 |

### 2. 开启 I2C 并安装依赖

在 Raspberry Pi OS 上执行：

```bash
sudo raspi-config          # Interface Options -> I2C -> Enable（如提示请重启）
sudo apt update
sudo apt install -y python3-smbus2 i2c-tools
i2cdetect -y 1             # 确认总线 1 上出现 76 或 77 等实际地址
```

务必在目标硬件上确认真实总线和地址，不要默认假设为 `0x77`。若地址上没有接入设备，读取通常会失败并报 `Errno 121 Remote I/O error`。

运行时代码除 `smbus2`（首次打开 BME280 总线时延迟导入）外只使用标准库。在 Raspberry Pi OS 上按上文用 apt 安装即可；在使用 pip 的环境中，也可通过可选依赖 `pip install '.[bme280]'` 安装 `smbus2>=0.4`。

### 3. 非 root 运行权限

默认 systemd 单元以 `root` 运行。若要以非特权用户运行，需把该用户加入 `i2c` 组，并确保 `/dev/i2c-*` 归属 `root:i2c` 且权限为 `0660`：

```bash
sudo usermod -aG i2c <user>
```

用户需重新登录，或在 systemd 服务中配置补充组并重启服务后，组成员身份才会生效。systemd 相关设置见下文“以非 root 用户运行”一节。

## 快速开始

以下命令都在项目根目录执行。开发和手动运行无需安装步骤，直接通过 `python3 -m sensor_nexus` 启动（要求 Python >= 3.10），但要与真实硬件通信必须先安装 `smbus2`。

### 1. 默认参数直接运行

```bash
python3 -m sensor_nexus
```

默认参数：HTTP 监听 `0.0.0.0:8000`，配置一个 `id` 为 `bme280`、位于 I2C 总线 `1`、地址 `0x77` 的 BME280，`strict_startup` 关闭，文件落盘关闭。

可在另一个终端验证：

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
| `file` | 字符串或 `null`，`null` | 要追加写入的 JSONL 文件路径；`null` 表示关闭落盘。支持展开 `~`，相对路径按进程当前工作目录解析；服务运行建议使用绝对路径 |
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
| `driver` | 字符串，`"bme280"` | 驱动名；必须在 `sensor_nexus.sensors.DRIVERS` 中注册（当前仅支持 `"bme280"`） |
| `bus` | 整数，`1` | I2C 总线号，须 `>= 0`（例如 `1` 对应 `/dev/i2c-1`） |
| `address` | 字符串或整数，`"0x77"` | I2C 地址，范围 `0x03`–`0x77`；支持十六进制字符串（`"0x76"`）、十进制整数（`118`）或十进制字符串（`"118"`），不接受布尔值 |
| `log_enabled` | 布尔值，`true` | 是否参与向 `logging.file` 的周期写入；为 `false` 时 HTTP 端点仍可正常访问该传感器 |
| `calibration` | 对象，见下节默认值 | 该传感器实例独立的校准参数 |
| `options` | 对象，`{}` | 预留给驱动扩展的自由格式字典，必须是 JSON 对象；内置 `bme280` 驱动当前忽略此字段 |

在 `GET /api/v1/sensors` 中，硬件字段 `address` 始终以两位小写十六进制字符串（如 `"0x76"` 或 `"0x77"`）返回，即使配置时写的是十进制整数。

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

### 配置优先级与合并规则

对应配置的总体优先级为：**显式 CLI 参数 > 配置文件 > 内置默认值**。

- **通用参数覆盖**：`--host`、`--port` 和 `--log-interval` 在显式给出时覆盖配置文件对应项。`--log-file` 在显式给出时覆盖 `logging.file`；省略时保留配置文件的 `logging.file`（包括 `null`），若仍无落盘路径再回退到校准文件中的 `log_file`。`--strict-startup` 可强制把 `strict_startup` 设为 `true`，但没有对应的 CLI 参数把配置文件中的 `strict_startup: true` 强制改回 `false`。
- **隐式默认传感器**：当配置中没有 `sensors` 数组时（包括未传 `--config`、普通配置文件缺少 `sensors` 或传入扁平校准文档），程序会创建一个默认 BME280 传感器（`id: "bme280"`、`bus: 1`、`address: "0x77"`）。此时以下单传感器 CLI 参数作用于该默认实例：
  - `--sensor-id`、`--bus`、`--address`
  - `--calibration-file`（导入扁平校准 JSON）
  - `--temp-offset`、`--pressure-offset`、`--humidity-offset`、`--altitude`、`--no-rh-temp-comp`、`--no-calibration`
- **显式 `sensors` 数组冲突**：如果配置文件包含 `sensors`，再传入 `--sensor-id`、`--bus`、`--address`、`--temp-offset`、`--pressure-offset`、`--humidity-offset`、`--altitude`、`--no-rh-temp-comp` 或 `--no-calibration` 会被拒绝执行（`load_config` 抛出 `ValueError`，CLI 报错退出），以免误改多个传感器实例。请把这些设置写进各传感器的 JSON 配置项中。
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
| `--sensor-id ID` | 隐式默认传感器的 `id`（不可用于带 `sensors` 的配置） |
| `--bus N` | 隐式默认传感器的 I2C 总线号 |
| `--address ADDR` | 隐式默认传感器的 I2C 地址，支持十六进制（`0x76`）或十进制（`118`） |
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

- `Error: invalid configuration: ...` —— JSON 语法错误、配置节含未知键、传感器 `id` 重复或非法、端口或地址越界、布尔字段类型不对，或单传感器 CLI 覆盖参数与 `sensors` 数组冲突。
- `Error: cannot start data logger: [Errno 13] Permission denied: ...` —— 运行服务的用户无权以追加模式打开配置的 `logging.file`。请修正文件/目录属主与权限，或把 `logging.file` 改到该用户可写的目录；`strict_startup: false` 不会跳过此检查。
- `Error: cannot bind HTTP server on ...: [Errno 98] Address already in use` —— 另一个进程（例如旧的服务实例或其他 Web 服务）已在监听该端口。安装脚本故意不会杀掉占用端口的进程。
- `Warning: sensor '...' not readable at startup: ...` —— 在 `strict_startup: false` 下启动仍会继续。请用 `i2cdetect -y <bus>` 检查总线，确认 `address` 与实际接入地址一致，并确认模块是 BME280（芯片 ID `0x60`）。

## HTTP API

所有端点都返回带有以下公共响应头的 JSON：

- `Content-Type: application/json; charset=utf-8`
- `Content-Length: ...`
- `Cache-Control: no-store`
- `Access-Control-Allow-Origin: *`

服务基于 `ThreadingHTTPServer` 使用 HTTP/1.1。API 方法只有 `GET` 和 `OPTIONS`：路由匹配时忽略查询字符串，并容忍已知路径末尾多出的 `/`。

| 方法 | 路径 | 说明 | 状态码 |
|---|---|---|---|
| `GET` | `/api/v1/health` | 进程存活状态、版本与 HTTP 服务运行时长（不保证传感器一定可读） | `200` |
| `GET` | `/api/v1/sensors` | 列出已配置传感器及其硬件参数、校准参数和最近一次读取状态 | `200` |
| `GET` | `/api/v1/sensors/{id}` | 实时读取单个传感器 | `200`；`{id}` 未知为 `404`；读取失败为 `503` |
| `GET` | `/api/v1/readings` | 实时读取全部已配置传感器 | 全部或部分成功为 `200`（失败项在 `errors` 中）；全部失败为 `503` |
| `OPTIONS` | 任意路径 | CORS 预检，返回 `{}` 及 `Access-Control-Allow-Methods: GET, OPTIONS` | `200` |
| `GET` | 未匹配路径 | 未找到路径 | `404` |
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

状态字段语义：

- `available` 在最近一次读取尝试未记录错误时为 `true`。
- `last_error` 保存最近一次读取失败的异常信息；最近一次读取成功时为 `null`。
- `last_read_at` 是最后一次**成功**读取的时间戳；读取失败后会保留上一次成功的时间戳，若从未成功过则为 `null`。

## 数据落盘格式（JSONL）

当 `logging.file` 设置为文件路径时：

1. `DataLogger.start()` 以追加模式打开文件（不存在则创建）。
2. 如果已有的非空文件末尾没有 `\n`，会先写入一个换行符，确保后续 JSON 对象各自独占一行。
3. 后台线程启动后立即写入第一轮记录，然后等待 `interval_seconds` 再重复执行。调度使用单调时钟以避免累计漂移；如果执行落后于计划，下一次运行会相对于当前时间重新安排。
4. 每个读取成功且 `log_enabled: true` 的传感器每次输出一行紧凑 JSON，结构与 `GET /api/v1/sensors/{id}` 的返回对象一致：

   ```json
   {"sensor": "bme280", "driver": "bme280", "timestamp": "2026-01-01T12:00:00+00:00", "values": {"temperature_c": 25.0, "pressure_hpa": 1013.25, "humidity_percent": 50.0}}
   ```

5. 周期落盘中某个传感器读取失败时，会向 stderr 打印错误，其他传感器仍照常写入。文件写入异常也会被后台循环捕获并记录到 stderr，并在下一周期继续尝试。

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

1. 检查 `python3` 存在且 `import smbus2` 成功；如果缺少 `smbus2`，执行 `apt-get update` 并安装 `python3-smbus2`。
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

手动部署同样需要先在系统 Python 环境中安装好 `python3-smbus2`。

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

1. 把目标用户加入 `i2c` 组，并确认 `/dev/i2c-1`（或你配置的总线设备）对该组可访问：

   ```bash
   sudo usermod -aG i2c <user>
   ls -l /dev/i2c-*
   ```

2. 使用 `sudo systemctl edit sensor-nexus.service` 创建 drop-in：

   ```ini
   [Service]
   User=<user>
   Group=<user>
   SupplementaryGroups=i2c
   ProtectHome=false
   ```

   - `SupplementaryGroups=i2c` 确保服务无需交互式登录会话也能访问 `/dev/i2c-*`。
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

测试套件使用 Python 内置的 `unittest` 和内存模拟的 `SMBus` 对象，既不需要 `smbus2`，也不需要真实 I2C 硬件。由于包含子进程和超时测试，完整测试大约需要 5 秒。

请在仓库根目录执行命令（测试以包形式导入 `tests.fake_smbus`）：

```bash
# 完整测试套件
python3 -m unittest discover -v

# 单个测试模块
python3 -m unittest tests.test_bme280 -v

# 单个测试方法
python3 -m unittest tests.test_bme280.BME280DriverTests.test_chip_id_mismatch_raises_and_closes_bus

# 免安装查看 CLI 帮助
python3 -m sensor_nexus --help

# 在本地随机端口启动（无硬件时默认非严格启动仍会启动 HTTP，读数接口返回 503）
python3 -m sensor_nexus --host 127.0.0.1 --port 0
```

测试覆盖范围包括：BME280 寄存器初始化顺序（每个 forced 周期先写 `CTRL_HUM` 再写 `CTRL_MEAS`）、校准寄存器解析与符号扩展、Bosch 参考补偿向量（ADC `519888` → `25.08°C`）、forced 模式时序与超时、I2C 断线重连重试、Magnus 湿度补偿与海平面气压公式、多传感器配置合并与 CLI 冲突、JSONL 追加与单传感器异常隔离、REST 路由/状态码/响应头，以及严格/非严格启动与 SIGTERM 清理。

仓库未配置 pytest、linter、格式化工具、类型检查器、Makefile 或 CI 工作流，请直接使用 `unittest`。

## 扩展新传感器

1. 在 `sensor_nexus/sensors/` 下新建模块，继承 `sensor_nexus/sensors/base.py` 中的 `Sensor`。
2. 设置类属性 `driver`（例如 `driver = "my_sensor"`），并实现：
   - `_read_values(self) -> dict[str, float]`：执行一次新的测量，只返回校准后的物理量字段（**不要**包含 `timestamp`；`Sensor.read()` 会把它封装为 `{sensor, driver, timestamp, values}`）。按驱动需要应用校准。
   - `_describe_hardware(self) -> dict`：返回静态硬件元数据，例如 `bus` 和 `address`。该方法在持有 `self._lock` 时被调用，**不得执行 I/O**，也不得再次获取同一把不可重入锁。
   - 可选重写 `close(self)` 释放底层资源（基类默认是空实现且不自动加锁；如需加锁请注意 `self._lock` 不可重入），并可重写 `_describe_calibration(self) -> dict` 以在 `GET /api/v1/sensors` 中提供校准元数据。
3. 在 `sensor_nexus/sensors/__init__.py` 的 `DRIVERS` 中注册类或工厂可调用对象。`create_sensor` 会以 `driver(cfg, bus_factory=bus_factory)` 形式调用它；`SensorConfig` 会自动校验 `driver in DRIVERS`。
4. 遵守以下项目约束：
   - 不要在模块顶层导入 `smbus2` 等第三方硬件库。应在默认总线工厂内延迟导入，并支持依赖注入（例如 `bus_factory` 参数），使测试无需 `smbus2` 或硬件也能运行。
   - 在 `sensor_nexus/sensors/` 内仅在 `if TYPE_CHECKING:` 下导入 `SensorConfig`。`sensor_nexus/config.py` 在运行时从 `sensor_nexus.sensors` 导入 `DRIVERS`，运行时反向导入 `SensorConfig` 会造成循环导入。
   - 注意 `_read_values` 和 `_describe_hardware` 都是在持有 `self._lock` 的情况下被调用的。
5. 使用模拟总线添加单元测试。只有当配置格式引入新的传感器级配置键时，才需要同步更新 `config.py` 的允许键集合和校验逻辑（驱动自定义参数也可放在已有的 `options` 字典中）。

## 项目约定与实现要点

- `GET` 只提供 `/api/v1/...` 路由；其他 GET 路径返回 `404`，`POST`/`PUT`/`DELETE`/`PATCH` 返回 `405`。
- 除与 I2C 硬件通信所需的延迟导入 `smbus2` 外，运行时依赖保持纯标准库（`pyproject.toml` 中 `dependencies = []`）。
- BME280 forced 模式每个周期都先写 `CTRL_HUM` 再写 `CTRL_MEAS`；I/O 异常时关闭并重新打开总线重试一次，再失败则抛出 `SensorError`。
- `Calibration.apply()` 只返回物理量键值；`Sensor.read()` 负责加上 `sensor`、`driver` 和 `timestamp` 封装。
- `DataLogger.start()` 在后台线程启动后立即记录一次，之后每隔 `interval_seconds` 记录；`record_once()` 使用 `_write_lock` 串行化写入。
- SIGTERM 信号处理器在主线程抛出 `KeyboardInterrupt`，让 `serve_forever()` 正常退出并进入 `finally` 清理（停止落盘器、关闭 HTTP 服务、关闭传感器），避免在主线程信号处理器中调用 `server.shutdown()` 造成死锁。
- 版本号同时位于 `pyproject.toml`（`project.version`）和 `sensor_nexus/__init__.py`（`__version__`）中，发布新版本时必须一起更新。
