# HTTP API

[Back to README](../../README-en.md) · Language: [中文](../api.md) / English

Related: [Web dashboard](web-dashboard.md) · [Configuration](configuration.md)

---

All JSON endpoints return `application/json; charset=utf-8`; Web UI routes return HTML/CSS/JS. Every response carries these common headers:

- `Content-Length: ...` (enables HTTP/1.1 keep-alive connections)
- `Cache-Control: no-store`
- `Access-Control-Allow-Origin: *`
- `X-Content-Type-Options: nosniff`

The server uses HTTP/1.1 and `ThreadingHTTPServer`. The only API methods are `GET` and `OPTIONS`: query strings are ignored when routing (and parsed by endpoints that support them), and trailing slashes on known paths are tolerated.

| Method | Path | Description | Status codes |
|---|---|---|---|
| `GET` | `/api/v1/health` | Process liveness, version, and HTTP server uptime (does not guarantee sensors are readable) | `200` |
| `GET` | `/api/v1/sensors` | List configured sensors with hardware parameters, calibration, and last-known read status | `200` |
| `GET` | `/api/v1/sensors/{id}` | Perform a fresh read of one sensor | `200`; `404` if `{id}` is unknown; `503` if reading fails |
| `GET` | `/api/v1/readings` | Perform a fresh read of all configured sensors | `200` if all or some succeed (with failures in `errors`); `503` if all fail |
| `GET` | `/api/v1/history` | Read historical JSONL records from the configured `logging.file` (time range, sensor filter, downsampling) | `200`; `400` for invalid parameters; `503` on log I/O errors |
| `GET` | `/` | Web dashboard HTML page (static assets at `/style.css` and `/app.js`) | `200` (HTML/CSS/JS) |
| `OPTIONS` | Any path | CORS preflight; returns `{}` with `Access-Control-Allow-Methods: GET, OPTIONS` | `200` |
| `GET` | Unmatched paths (such as `/index.html`, `/favicon.ico`, `/unknown`) | Not found | `404` |
| `POST`/`PUT`/`DELETE`/`PATCH` | Any path | Method not allowed; includes `Allow: GET, OPTIONS` | `405` |

## `GET /api/v1/health`

Synthetic example:

```json
{
  "status": "ok",
  "version": "0.1.0",
  "uptime_seconds": 12.345
}
```

## `GET /api/v1/sensors/{id}`

With `altitude_m` set to `100.0`, synthetic values look like:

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

- `timestamp` is an ISO 8601 local-time string with timezone offset, to second precision, generated after the sensor read finishes.
- `pressure_sea_level_hpa` is present only when `altitude_m` is non-null.

A DHT11 sensor's `values` contain only temperature and humidity (synthetic example):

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

A DS18B20 sensor's `values` contain only temperature (synthetic example):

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

If reading fails (`503`), the body looks like:

```json
{
  "error": "failed to read sensor 'bme280': <reason>",
  "sensor": "bme280"
}
```

An unknown `id` returns `404` with a body such as `{"error": "sensor '<id>' not found"}`, and other unmatched GET paths return `{"error": "not found"}`.

## `GET /api/v1/readings`

Partial-success synthetic example (one working sensor, one failing sensor):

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

Each array element has the following structure (status fields reflect the most recent read attempt):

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

For an SPI sensor the hardware fields are `"interface": "spi"`, `"bus": 0`, `"chip_select": 0`, `"max_speed_hz": 1000000`, and `"spi_mode": 0` (no `"address"`). A DHT11 (GPIO) sensor returns `"interface": "gpio"`, `"gpio_chip": 0`, `"pin": 4` (no `"bus"` or `"address"`), with `"pressure_offset": 0.0` and `"altitude_m": null` in `calibration`. A DS18B20 (1-Wire) sensor returns `"interface": "w1"`, `"rom": "28-000000123456"` (the auto-detected ROM from the latest successful read if `rom` is not configured, or `null` before any successful read), and `"w1_path": "/sys/bus/w1/devices"` (no `"bus"`, `"address"`, or `"pin"`), with `"pressure_offset": 0.0`, `"humidity_offset": 0.0`, and `"altitude_m": null` in `calibration`. The other status and `calibration` fields are the same as above.

Status semantics:

- `available` is `true` when there is no recorded error from the most recent read attempt.
- `last_error` holds the latest exception message if the last read failed, otherwise `null`.
- `last_read_at` is the timestamp of the last **successful** read; it remains at the previous successful timestamp after a failed read, or `null` if no read has succeeded yet.

## `GET /api/v1/history`

Reads historical records from the server-configured `logging.file` (a JSONL file). **The endpoint only ever reads `logging.file` from configuration and never accepts a file path from the client**, so it cannot be used to read arbitrary server files. When `logging.file` is not configured it returns `200` with `"enabled": false` and an empty `series` (not an error).

Optional query parameters:

| Parameter | Type / default | Description |
|---|---|---|
| `sensor` | string, no filter by default | Return only records for this sensor `id`; omit to return all sensors grouped by id |
| `hours` | float, `24` | Relative window length in hours; must be `> 0` and `<= 8784` (366 days). Window end is `end` (or current time when omitted) |
| `start` / `end` | ISO 8601 string or numeric epoch seconds, unset | Explicit inclusive bounds. An explicit `start` overrides `hours`; giving only `end` defaults `start` to 24 hours before `end`. `start > end` returns `400` |
| `limit` | integer, `1200` | Maximum points per sensor, range `1`–`10000`. Larger series are downsampled with LTTB so physical metrics stay time-aligned and selected points are real samples |

Tip: when passing ISO timestamps with timezone offsets in curl, URL-encode `+` as `%2B`, or use `Z` / epoch seconds to avoid escaping issues.

Synthetic response example:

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

- `ts` is epoch seconds (float, UTC) and `values` contains only finite numeric fields. Malformed JSON lines, records missing required fields, and `NaN`/`Infinity` values are safely skipped.
- Scanning proceeds backward from the end of the file in chunks (at most 64 MiB or 200,000 matched raw records by default), so huge logs are never loaded into memory all at once. If a scan cap stops the scan before the full requested window is covered, the response reports `"truncated": true`.
- If multiple lines share the same `ts` for one sensor, the later line in the file wins. Points in each `series` array are sorted by `ts` ascending.

## `GET /` (Web dashboard)

The root path `/` serves the dashboard HTML page directly (`text/html; charset=utf-8`), with static assets at `/style.css` and `/app.js`. The HTML response carries a strict `Content-Security-Policy` allowing only same-origin scripts/styles and same-origin fetches plus `data:` images, and disallowing inline scripts and inline styles. Outside `/`, `/style.css`, `/app.js`, and `/api/v1/...` endpoints, all other GET paths (including `/api/v1/ui`, `/index.html`, `/unknown`, `/api/v2/readings`) return `404`.

For dashboard usage, see [Web dashboard](web-dashboard.md); for the JSONL log format used by history, see [Configuration](configuration.md).
