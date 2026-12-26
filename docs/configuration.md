# 配置说明与 CLI 参考

[返回 README](../README.md) · 语言：中文 / [English](en/configuration.md)

相关文档：[硬件接线与系统准备](hardware.md) · [HTTP API](api.md) · [故障排查](deployment.md#故障排查)

---

## 配置文件与通用规则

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

## `server` 字段

| 字段 | 类型 / 默认值 | 说明 |
|---|---|---|
| `host` | 字符串，`"0.0.0.0"` | HTTP 绑定地址；必须是非空字符串 |
| `port` | 整数，`8000` | HTTP 端口，范围 `0`–`65535`；`0` 表示绑定随机可用端口（主要用于测试） |
| `strict_startup` | 布尔值，`false` | 为 `true` 时启动读数自检失败即中止启动（退出码 1）；为 `false` 时即使传感器暂不可读也照常启动 HTTP，并在后续请求中按需重试 |

### `strict_startup` 控制什么、不控制什么

- `strict_startup: true` 时，进程创建完所有传感器对象后会依次调用 `read()` 自检，并在首个失败处停止。任一传感器失败时，进程关闭所有已创建的传感器，输出 `Error: sensor startup check failed: ...`，在对外提供 HTTP 服务前以状态码 `1` 退出。
- `strict_startup: false`（默认）时，进程仍会对每个传感器尝试一次启动预热 `read()` 以填充初始状态。失败只向 stderr 打印一行 `Warning: sensor '<id>' not readable at startup: ...`。HTTP 服务照常启动，后续请求会发起新的实时读取。
- 运行时重试行为与 `strict_startup` 无关：BME280 驱动内部会对读取异常关闭总线并重连重试一次，DHT11 按最小采样间隔最多尝试 4 次，DS18B20 对 CRC/解析/上电复位读数最多尝试 3 次；传感器仍不可读时端点返回 `503`。硬件恢复后后续请求会自动成功，无需重启服务。
- `strict_startup` 只控制启动时的传感器读取自检。它**不会**让配置错误、HTTP 端口绑定失败或数据落盘文件打开/权限错误变成非致命错误；这些情况始终会导致启动中止。

在 systemd 下使用仓库默认的 `Restart=always` 和 `RestartSec=5` 时，`strict_startup: true` 配合不可读传感器会让服务退出并每 5 秒重启一次，直到传感器恢复可读。使用 `strict_startup: false` 时，HTTP API 保持在线，健康检查和状态端点可用，而传感器读数端点报告读取失败。

## `logging` 字段

| 字段 | 类型 / 默认值 | 说明 |
|---|---|---|
| `file` | 字符串或 `null`，`null` | 要追加写入的 JSONL 文件路径；`null` 表示关闭落盘（Web 历史曲线也同时不可用）。支持展开 `~`，相对路径按进程当前工作目录解析；服务运行建议使用绝对路径 |
| `interval_seconds` | 数值，`300` | 后台两次落盘之间的间隔秒数，必须大于 `0` |

落盘启动行为：

- 设置 `logging.file` 时，程序会先创建其父目录（`os.makedirs(..., exist_ok=True)`），并在进入 `serve_forever()` 之前以追加模式打开文件。
- 打开文件需要对已有文件（或待创建文件的父目录）具备写权限。非 root 用户直接把 `logging.file` 指向 `/var/log` 这类 root 所有的目录会因 `Permission denied` 失败。
- 如果数据落盘器无法启动，进程会关闭 HTTP 监听 socket 和所有传感器，并以 `Error: cannot start data logger: ...` 退出（退出码 1），不受 `strict_startup` 影响。

## `sensors` 数组元素

可同时配置多个 BME280（不同 I2C 总线/地址、不同 SPI 总线/片选）、DHT11（不同 GPIO 引脚或 gpiochip）与 DS18B20（同一或不同 1-Wire 总线上的不同 `rom`），支持 I2C、SPI、GPIO、1-Wire（`w1`）混合挂载，每个实例有独立的 `id`、校准参数和 `log_enabled` 开关。

`sensors` 一旦存在就必须是非空数组，且各元素的 `id` 不可重复。每个元素支持以下字段：

| 字段 | 类型 / 默认值 | 说明 |
|---|---|---|
| `id` | 字符串，必填 | 实例标识符，须匹配 `^[A-Za-z0-9_-]+$`；用于 URL 和 JSON 输出 |
| `driver` | 字符串，`"bme280"` | 驱动名；必须在 `sensor_nexus.sensors.DRIVERS` 中注册（当前支持 `"bme280"`、`"dht11"` 和 `"ds18b20"`） |
| `interface` | 字符串，省略时 `bme280` 为 `"i2c"`、`dht11` 为 `"gpio"`、`ds18b20` 为 `"w1"` | 接口类型：`"i2c"`、`"spi"`、`"gpio"` 或 `"w1"`。`bme280` 只允许 `"i2c"`/`"spi"`，`dht11` 只允许 `"gpio"`，`ds18b20` 只允许 `"w1"`，驱动与接口不匹配即报错 |
| `bus` | 整数，I2C 为 `1`、SPI 为 `0` | 总线号，须 `>= 0`；I2C 下对应 `/dev/i2c-<bus>`，SPI 下对应 `/dev/spidev<bus>.<chip_select>` 的总线号。省略时按 `interface` 取默认 `1`（I2C）或 `0`（SPI）。**不用于 `gpio` 或 `w1` 接口**，这两种接口下显式写 `bus`（包括显式写 `null`）会报错 |
| `address` | 字符串或整数，`"0x77"` | I2C 从机地址，范围 `0x03`–`0x77`；支持十六进制字符串（`"0x76"`）、十进制整数（`118`）或十进制字符串（`"118"`），不接受布尔值。**仅 `interface: "i2c"` 可写**；在 `interface: "spi"`、`"gpio"` 或 `"w1"` 下显式写 `address` 都会被拒绝 |
| `chip_select` | 整数，`0`（SPI 默认） | SPI 片选（设备）号，范围 `0`–`255`，即 `/dev/spidev<bus>.<chip_select>` 中的 `<chip_select>`（如 CE0 为 `0`、CE1 为 `1`）。**仅 `interface: "spi"` 可设置** |
| `max_speed_hz` | 整数，`1000000` | SPI 时钟频率（Hz），范围 `1`–`10000000`（BME280 SPI 最大时钟 10 MHz）。**仅 `interface: "spi"` 可设置** |
| `spi_mode` | 整数，`0` | SPI 模式，只能是 `0`（CPOL=0, CPHA=0）或 `3`（CPOL=1, CPHA=1），BME280 不支持模式 1/2。**仅 `interface: "spi"` 可设置** |
| `pin` | 整数，无默认（GPIO 必填） | BCM GPIO 编号（gpiochip 线路偏移量），范围 `0`–`1023`，必须是整数且不能为布尔值。**仅 `interface: "gpio"`（DHT11）可用且必填**；I2C/SPI/W1 下写出报错 |
| `gpio_chip` | 整数，`0` | GPIO 芯片编号，`0` 对应 `/dev/gpiochip0`、`1` 对应 `/dev/gpiochip1`，范围 `0`–`1023`，必须是整数且不能为布尔值。**仅 `interface: "gpio"` 可设置** |
| `rom` | 字符串或 `null`，`null` | DS18B20 的 1-Wire ROM 标识，**仅 `interface: "w1"`（DS18B20）可设置**。接受 `"28-000000123456"`（sysfs 目录名格式）、12 位十六进制序列号（如 `"000000123456"`）或以 `"28"` 开头的 16 位完整 ROM 码（如 `"280000001234560b"`），统一规范化为小写 `"28-xxxxxxxxxxxx"`；家族码不是 `28`（如 `10-`、`22-`）或格式非法即报错。省略时仅当总线上恰好只有一颗 `28-*` 设备才自动选用，否则读取时报错并提示填写 `rom` |
| `log_enabled` | 布尔值，`true` | 是否参与向 `logging.file` 的周期写入；为 `false` 时 HTTP 端点仍可正常访问该传感器 |
| `calibration` | 对象，见下节默认值 | 该传感器实例独立的校准参数（DHT11 不支持气压校准项；DS18B20 仅支持 `temp_offset`，见下节） |
| `options` | 对象，`{}` | 预留给驱动扩展的自由格式字典，必须是 JSON 对象；内置 `bme280`、`dht11` 与 `ds18b20` 驱动当前均忽略此字段（总线/GPIO/ROM 参数使用上面的独立字段） |

补充规则：

- `chip_select`、`max_speed_hz`、`spi_mode` 必须是整数（不接受布尔值 `true`/`false`）；它们只在 `interface: "spi"` 时允许出现，在 `interface: "i2c"`、`"gpio"` 或 `"w1"` 下写出即报错。反过来，非 I2C 接口（`spi`、`gpio`、`w1`）都不能写 `address`。
- `pin` 和 `gpio_chip` 只在 `interface: "gpio"` 时允许出现；GPIO 下也不允许写 `bus`。在 `SensorConfig` 内部，GPIO 与 1-Wire（`w1`）传感器的 `bus` 与 `address` 都会被规范化为 `None`（`w1` 下 `pin`、`gpio_chip` 也保持 `None`）。
- `rom` 只在 `interface: "w1"` 时允许出现；`bme280`/`dht11` 写 `rom` 会被拒绝（`ds18b20` 自身也只允许 `interface: "w1"`）。DS18B20 接在哪个 GPIO 引脚由内核 `dtoverlay=w1-gpio`（可选 `gpiopin=N`）决定，与配置中的 `pin` 无关。
- 在 `GET /api/v1/sensors` 中：I2C 传感器返回 `"interface": "i2c"`、`"bus"` 和两位小写十六进制字符串 `"address"`（如 `"0x76"`，即使配置时写的是十进制整数）；SPI 传感器返回 `"interface": "spi"`、`"bus"`、`"chip_select"`、`"max_speed_hz"`、`"spi_mode"`，不返回 `address`；GPIO 传感器返回 `"interface": "gpio"`、`"gpio_chip"`、`"pin"`，不返回 `bus` 和 `address`；DS18B20（1-Wire）传感器返回 `"interface": "w1"`、`"rom"` 和 `"w1_path"`（默认 `"/sys/bus/w1/devices"`），不返回 `bus`、`address`、`pin` 或 `gpio_chip`。DS18B20 的 `"rom"` 在未显式配置时为最近一次成功读取自动识别到的 ROM（尚未成功读取过则为 `null`），这样方便你在 `GET /api/v1/sensors` 里查到 ROM 后写回配置文件固定下来。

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

DS18B20 单传感器配置示例（接在 1-Wire 总线上；省略 `interface` 自动为 `"w1"`；省略 `rom` 则在仅有一颗 DS18B20 时自动识别）：

```json
{
  "sensors": [
    {
      "id": "pipe_temp",
      "driver": "ds18b20",
      "rom": "28-000000123456",
      "log_enabled": true,
      "calibration": {
        "enabled": true,
        "temp_offset": 0.0
      }
    }
  ]
}
```

同一 1-Wire 总线上挂多颗 DS18B20 时，为每颗设置各自的 `rom`（目录名来自 `ls /sys/bus/w1/devices/`），也可以和 BME280、DHT11 混在同一个 `sensors` 数组里：

```json
{
  "sensors": [
    { "id": "indoor_bme280", "driver": "bme280", "interface": "i2c", "bus": 1, "address": "0x77" },
    { "id": "desk_dht11", "driver": "dht11", "pin": 17 },
    { "id": "pipe_in", "driver": "ds18b20", "rom": "28-000000123456" },
    { "id": "pipe_out", "driver": "ds18b20", "rom": "28-000000abcdef" }
  ]
}
```

> 注意：仓库自带的 `config.example.json` 默认只包含一个 I2C BME280，以免未接 DHT11 或 DS18B20 的部署在未接线的总线/引脚上发起采样；接入 DHT11 或 DS18B20 时请按上面的示例在 `sensors` 中添加对应条目。

## `calibration` 字段

温度、气压、湿度偏移量；基于 Magnus 公式（保持水蒸气分压不变）的温度偏移湿度补偿；基于 ISA 公式按海拔换算海平面气压（QNH）。`Calibration.apply()` 只处理读数中存在的物理量：DHT11 支持温度/湿度偏移与湿度温补，不支持气压偏移与海拔换算（配置阶段即拒绝非零 `pressure_offset` 与非空 `altitude_m`）；DS18B20 只支持温度偏移，配置阶段拒绝非零 `pressure_offset`、非零 `humidity_offset` 与非空 `altitude_m`。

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

**DS18B20 的校准差异**：

- DS18B20 的 `values` 只包含 `temperature_c`（不含湿度、气压或海平面气压），输出同样四舍五入保留两位小数。芯片原生分辨率支持 9/10/11/12 位（默认 12 位对应 0.0625 °C 步进，由内核驱动处理），更细的步进在保留两位小数后可能表现为 `21.38` 这类数值。
- `temp_offset` 与 `enabled` 正常生效；由于 `values` 中没有湿度，`rh_temp_compensation` 和 `humidity_offset` 不会产生实际输出，但非零 `humidity_offset` 仍会在配置阶段被拒绝（见下一条），以免误配。
- DS18B20 没有气压和湿度传感器，因此 `calibration` 中 `pressure_offset` 只能是 `0.0`、`humidity_offset` 只能是 `0.0`（写非零值报错），`altitude_m` 只能是 `null`（写数值报错）。通用模板里保留 `pressure_offset: 0.0`、`humidity_offset: 0.0` 和 `altitude_m: null` 是允许的。

## 配置优先级与合并规则

对应配置的总体优先级为：**显式 CLI 参数 > 配置文件 > 内置默认值**。

- **通用参数覆盖**：`--host`、`--port` 和 `--log-interval` 在显式给出时覆盖配置文件对应项。`--log-file` 在显式给出时覆盖 `logging.file`；省略时保留配置文件的 `logging.file`（包括 `null`），若仍无落盘路径再回退到校准文件中的 `log_file`。`--strict-startup` 可强制把 `strict_startup` 设为 `true`，但没有对应的 CLI 参数把配置文件中的 `strict_startup: true` 强制改回 `false`。
- **隐式默认传感器**：当配置中没有 `sensors` 数组时（包括未传 `--config`、普通配置文件缺少 `sensors` 或传入扁平校准文档），程序默认创建一个 BME280 传感器（`driver: "bme280"`、`id: "bme280"`、`interface: "i2c"`、`bus: 1`、`address: "0x77"`）；若显式指定 `--driver dht11` 或 `--driver ds18b20`，则创建对应的隐式 DHT11（`id` 默认 `"dht11"`，`interface` 默认 `"gpio"`）或隐式 DS18B20（`id` 默认 `"ds18b20"`，`interface` 默认 `"w1"`）。此时以下单传感器 CLI 参数作用于该默认实例：
  - `--driver`、`--sensor-id`、`--bus`、`--address`、`--interface`、`--chip-select`、`--max-speed-hz`、`--spi-mode`、`--pin`、`--gpio-chip`、`--rom`
  - `--calibration-file`（导入扁平校准 JSON）
  - `--temp-offset`、`--pressure-offset`、`--humidity-offset`、`--altitude`、`--no-rh-temp-comp`、`--no-calibration`
- **隐式传感器的 SPI 参数约束**：使用 `--interface spi` 时，`bus` 未给出则默认为 `0`，`chip_select` 默认 `0`、`max_speed_hz` 默认 `1000000`、`spi_mode` 默认 `0`。`--interface spi` 与 `--address` 互斥（报 `ValueError`）；`--chip-select`、`--max-speed-hz`、`--spi-mode` 只能用于 SPI（即只能与 `--interface spi` 一起用，不能在不指定 `--interface spi` 时单独使用，也不能用于 I2C、GPIO 或 `w1`）。隐式默认传感器的 `interface` 只能通过 CLI `--interface` 指定，JSON 配置文件顶层的 `interface` 键不会映射到隐式默认传感器（请使用 `sensors` 数组配置接口）。
- **隐式传感器的 GPIO / DHT11 参数约束**：`--driver dht11` 时 `interface` 默认 `"gpio"`；`pin` 必填（`--pin`），`gpio_chip` 默认 `0`（可用 `--gpio-chip` 指定）。`--interface gpio` 与 `--address`、`--bus`、`--chip-select`、`--max-speed-hz`、`--spi-mode` 均互斥；`--pin` 和 `--gpio-chip` 只能用于 `gpio` 接口（例如不能与 BME280 搭配）。使用 `--driver dht11` 时也不能传非零 `--pressure-offset` 或 `--altitude`。扁平校准 JSON 文件若含非零 `pressure_offset` 或非空 `altitude_m`，作用于隐式 DHT11 时同样会被拒绝。
- **隐式传感器的 1-Wire / DS18B20 参数约束**：`--driver ds18b20` 时 `interface` 默认 `"w1"`，`rom` 可选（通过 `--rom` 指定；不指定时仅当总线上恰好只有一颗 `28-*` 设备才自动选用）。`--interface w1` 与 `--address`、`--bus`、`--pin`、`--gpio-chip` 及所有 SPI 参数均互斥；`--rom` 只能用于 `interface` 为 `w1` 的传感器（例如不能与默认 BME280 搭配）。使用 `--driver ds18b20` 时不能传非零 `--pressure-offset`、非零 `--humidity-offset` 或 `--altitude`（`--pressure-offset 0` 和 `--humidity-offset 0` 允许）。扁平校准 JSON 文件若含上述非默认压力/湿度/海拔值，作用于隐式 DS18B20 时同样会被拒绝。
- **显式 `sensors` 数组冲突**：如果配置文件包含 `sensors`，再传入 `--driver`、`--sensor-id`、`--bus`、`--address`、`--interface`、`--chip-select`、`--max-speed-hz`、`--spi-mode`、`--pin`、`--gpio-chip`、`--rom`、`--temp-offset`、`--pressure-offset`、`--humidity-offset`、`--altitude`、`--no-rh-temp-comp` 或 `--no-calibration` 会被拒绝执行（`load_config` 抛出 `ValueError`，CLI 报错退出），以免误改多个传感器实例。请把这些设置写进各传感器的 JSON 配置项中。
- **`--calibration-file` 的特殊性**：它用于向隐式默认传感器导入扁平校准文件，可包含校准字段以及 `log_file` / `log_interval_seconds`，其他键会被拒绝。它与定义了 `sensors` 的配置文件一起使用时不会触发上述冲突，但其校准字段不会写入 `sensors` 中的实例（多传感器应为每个实例直接配置 `calibration`），仅 `log_file` / `log_interval_seconds` 仍按上述日志优先级作为回退值生效。此外，不能把一个扁平校准 `--config` 与 `--calibration-file` 同时使用，否则报错。
- **不隐式加载校准文件**：程序不会自动读取家目录或其他默认位置的校准 JSON，必须通过 `--config`、`--calibration-file` 或校准 CLI 参数显式指定。
- **扁平校准 JSON 作为 `--config`**：当 JSON 顶层没有 `sensors` 键，且至少包含一个校准字段或 `log_file` / `log_interval_seconds` 时，会被识别为扁平校准文档。它的校准字段会映射到默认传感器，`log_file` / `log_interval_seconds` 会映射到日志配置。此类文档不允许混入其他顶层键（包括 `server`、`logging` 配置节）；多传感器或完整配置请使用带 `sensors` 的标准结构。

## CLI 参数参考

以 `python3 -m sensor_nexus --help` 的输出为准。

| 参数 | 含义 |
|---|---|
| `--config PATH` | 从 `PATH` 加载 JSON 配置文件 |
| `--host HOST`、`--port PORT` | 覆盖 HTTP 绑定地址与端口（`0`–`65535`） |
| `--strict-startup` | 强制在传感器启动自检读取失败时中止启动 |
| `--driver {bme280,dht11,ds18b20}` | 隐式默认传感器的驱动（默认 `bme280`；选 `dht11` 时默认 `interface=gpio`、`id=dht11`；选 `ds18b20` 时默认 `interface=w1`、`id=ds18b20`；不可用于带 `sensors` 的配置） |
| `--sensor-id ID` | 隐式默认传感器的 `id`（默认为驱动名 `bme280` / `dht11` / `ds18b20`；不可用于带 `sensors` 的配置） |
| `--bus N` | 隐式默认传感器的 I2C/SPI 总线号（I2C 默认 `1`，SPI 默认 `0`；不可与 GPIO 或 `w1` 接口同用） |
| `--address ADDR` | 隐式默认传感器的 I2C 地址，支持十六进制（`0x76`）或十进制（`118`）；不可与 `--interface spi`、`gpio` 或 `w1` 同用 |
| `--interface {i2c,spi,gpio,w1}` | 隐式默认传感器的接口（默认 `i2c`；`--driver dht11` 时默认 `gpio`，`--driver ds18b20` 时默认 `w1`；不可用于带 `sensors` 的配置） |
| `--chip-select N` | 隐式默认传感器的 SPI 片选号（默认 `0`，范围 `0`–`255`；需配合 `--interface spi`） |
| `--max-speed-hz HZ` | 隐式默认传感器的 SPI 时钟 Hz（默认 `1000000`，范围 `1`–`10000000`；需配合 `--interface spi`） |
| `--spi-mode MODE` | 隐式默认传感器的 SPI 模式，取 `0`（默认）或 `3`（需配合 `--interface spi`） |
| `--pin N` | DHT11 的 BCM GPIO 编号（gpiochip 线路偏移量，范围 `0`–`1023`；`--driver dht11` 时必填） |
| `--gpio-chip N` | DHT11 所在的 gpiochip 编号（默认 `0` 即 `/dev/gpiochip0`，范围 `0`–`1023`；仅 GPIO 接口可用） |
| `--rom ROM` | DS18B20 的 1-Wire ROM 标识（如 `28-000000123456`，也接受 12 位序列号十六进制或 16 位完整 ROM 码；仅 `w1` 接口可用；总线上只有一颗 DS18B20 时可省略） |
| `--calibration-file PATH` | 为隐式默认传感器导入扁平校准 JSON 文件 |
| `--temp-offset X`、`--pressure-offset X`、`--humidity-offset X` | 覆盖校准偏移量（作用于隐式默认传感器） |
| `--altitude METERS` | 设置 `altitude_m`（作用于隐式默认传感器） |
| `--no-rh-temp-comp` | 关闭基于温度偏移的湿度补偿（作用于隐式默认传感器） |
| `--no-calibration` | 将 `calibration.enabled` 设为 `false`（作用于隐式默认传感器）；若设置了 `altitude_m`，海平面气压仍会换算 |
| `--log-file PATH` | 把 JSONL 记录追加到 `PATH`（覆盖 `logging.file`） |
| `--log-interval SECONDS` | 覆盖 `logging.interval_seconds`（必须 `> 0`） |
| `--version` | 打印包版本并退出 |

## 数据落盘格式（JSONL）

当 `logging.file` 设置为文件路径时：

1. `DataLogger.start()` 以追加模式打开文件（不存在则创建）。
2. 如果已有的非空文件末尾没有 `\n`，会先写入一个换行符，确保后续 JSON 对象各自独占一行。
3. 后台线程启动后立即写入第一轮记录，然后等待 `interval_seconds` 再重复执行。调度使用单调时钟以避免累计漂移；如果执行落后于计划，下一次运行会相对于当前时间重新安排。
4. 每个读取成功且 `log_enabled: true` 的传感器每次输出一行紧凑 JSON，结构与 `GET /api/v1/sensors/{id}` 的返回对象一致：

   ```json
   {"sensor": "bme280", "driver": "bme280", "timestamp": "2026-01-01T12:00:00+00:00", "values": {"temperature_c": 25.0, "pressure_hpa": 1013.25, "humidity_percent": 50.0}}
   ```

5. 周期落盘中某个传感器读取失败时，会向 stderr 打印错误，其他传感器仍照常写入。文件写入异常也会被后台循环捕获并记录到 stderr，并在下一周期继续尝试。DHT11 的落盘记录与 HTTP 读数结构相同，`values` 仅含 `temperature_c` 和 `humidity_percent`；DS18B20 的 `values` 仅含 `temperature_c`，历史接口与历史曲线会按各传感器自身的指标键正常展示。

运行注意事项：

- 落盘器在进程整个生命周期内保持文件句柄打开。如果外部工具通过重命名文件来轮转日志，之后需要重启 `sensor-nexus`（或使用 `copytruncate` 这类在原 inode 上继续写入的方式），否则进程会继续写入已改名的旧 inode。
- 默认 systemd 单元设置了 `PrivateTmp=true`，服务拥有私有的 `/tmp` 命名空间。在 systemd 下请避免把 `/tmp/...` 用作持久化日志目录（快速开始中的 `/tmp` 示例面向前台手动运行），改用 `/var/log/sensor-nexus/` 这类专用目录，并确保服务用户对其有写权限。

## 故障排查

配置错误、端口冲突、权限不足、传感器不可读、DHT11 时序错误与 DS18B20 1-Wire 错误的排查方法见[部署与故障排查](deployment.md#故障排查)。
