# HTTP API

[返回 README](../README.md) · 语言：中文 / [English](en/api.md)

相关文档：[Web 仪表盘](web-dashboard.md) · [配置说明](configuration.md)

---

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

## `GET /api/v1/health`

合成示例：

```json
{
  "status": "ok",
  "version": "0.1.0",
  "uptime_seconds": 12.345
}
```

## `GET /api/v1/sensors/{id}`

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

DS18B20 传感器的 `values` 只包含温度（合成示例）：

```json
{
  "sensor": "pipe_temp",
  "driver": "ds18b20",
  "timestamp": "2026-01-01T12:00:00+00:00",
  "values": {
    "temperature_c": 25.06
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

## `GET /api/v1/readings`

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

## `GET /api/v1/sensors`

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

SPI 传感器的硬件元数据字段形如 `"interface": "spi"`、`"bus": 0`、`"chip_select": 0`、`"max_speed_hz": 1000000`、`"spi_mode": 0`（不含 `address`）。DHT11（GPIO）传感器返回 `"interface": "gpio"`、`"gpio_chip": 0`、`"pin": 4`（不含 `bus` 与 `address`），其 `calibration` 中 `pressure_offset` 为 `0.0`、`altitude_m` 为 `null`。DS18B20（1-Wire）传感器返回 `"interface": "w1"`、`"rom": "28-000000123456"`（未配置 `rom` 时为最近成功读取自动识别的 ROM，尚未成功读取过则为 `null`）和 `"w1_path": "/sys/bus/w1/devices"`（不含 `bus`、`address`、`pin`），其 `calibration` 中 `pressure_offset` 为 `0.0`、`humidity_offset` 为 `0.0`、`altitude_m` 为 `null`。其余状态与 `calibration` 字段与上例相同。

状态字段语义：

- `available` 在最近一次读取尝试未记录错误时为 `true`。
- `last_error` 保存最近一次读取失败的异常信息；最近一次读取成功时为 `null`。
- `last_read_at` 是最后一次**成功**读取的时间戳；读取失败后会保留上一次成功的时间戳，若从未成功过则为 `null`。

## `GET /api/v1/history`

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

## `GET /`（Web 仪表盘）

根路径 `/` 直接返回单页仪表盘 HTML（`text/html; charset=utf-8`），静态资源位于 `/style.css` 与 `/app.js`。HTML 响应带严格的内容安全策略（`Content-Security-Policy`，仅允许同源脚本/样式与同源自请求、`data:` 图标，禁止内联脚本和内联样式）。除 `/`、`/style.css`、`/app.js` 这三个静态路径以及 `/api/v1/...` 接口外，其余 GET 路径（包括 `/api/v1/ui`、`/index.html`、`/unknown`、`/api/v2/readings`）一律返回 `404`。

Web 仪表盘的使用说明见 [Web 仪表盘](web-dashboard.md)；历史曲线依赖的数据格式见[配置说明](configuration.md)中的 JSONL 落盘部分。
