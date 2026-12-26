# Web Dashboard

[Back to README](../../README-en.md) · Language: [中文](../web-dashboard.md) / English

Related: [HTTP API](api.md) · [Logging configuration](configuration.md)

---

The built-in offline Web dashboard is served at `/`; see [HTTP API](api.md) for routes and response headers.

Open `http://<device-address>:<port>/` in a browser (startup stderr also prints `Web UI: http://.../`). The dashboard is served entirely by Sensor Nexus itself and **needs no internet access to CDNs, fonts, or chart libraries**, making it well suited to isolated LANs and Raspberry Pi deployments.

## Current readings

- Large, high-contrast value cards with units (temperature, humidity, pressure, plus sea-level pressure automatically when `altitude_m` is configured; numeric fields from other drivers also get cards automatically; DHT11 shows only temperature and humidity cards and DS18B20 shows only a temperature card, never flashing humidity or pressure placeholders before the first reading). Each card footer shows the delta from the previous successful reading.
- Top strip includes the sensor selector (with multiple sensors, switching updates current readings, live curves, and history together, and each sensor’s live buffer is kept separately in page memory), hardware/logging summary (I2C shows address and `I²C <bus>`; SPI shows `SPI <bus>.<chip_select>`; GPIO/DHT11 shows `GPIO <gpio_chip>:<pin>`; 1-Wire/DS18B20 shows `1-Wire` plus the ROM ID when known, such as `28-000000123456`), status dot, last-updated time, and next-update countdown.
- On a read failure or network outage an alert banner appears and the last known values stay visible (marked as last known / slightly dimmed) instead of flashing blanks. Status returns to online automatically once reads succeed.

## Live trend curves

- **Updates every 5 seconds by default** by polling `/api/v1/readings` and accumulating samples in browser memory (nothing extra is written to disk).
- **Adjustable interval**: dropdown presets of `1`, `2`, `5` (default), `10`, `15`, `30`, `60`, and `300` seconds, plus Pause/Resume and Refresh now (manual refresh also works while paused without resuming auto-refresh). When DHT11 is polled every `1` second or refreshed rapidly by hand, the driver still paces start signals at least ~1.1 s apart (sleeping briefly if needed) to protect the sensor and return fresh readings. Each DS18B20 read waits for a kernel temperature conversion (up to ~0.75 s at the default 12-bit resolution), and reading several DS18B20s on one bus sequentially takes longer still, so a refresh interval of `5` seconds (the default) or longer is recommended (in-flight polling guards prevent overlapping reads of the same instance).
- **Adjustable window**: 5m, 15m (default), 30m, 1h, 2h; metric chips toggle individual curves on or off.
- Each physical metric is plotted in its own single-unit Y-axis panel (so °C, %RH, and hPa scales never flatten one another), showing latest, min, avg, and max. Supports mouse hover, touch scrubbing, and keyboard navigation (arrow keys / `Home` / `End` / `Esc`) for exact timestamp and value lookup. Long data gaps (outages) break the line instead of bridging with a straight line.
- Polling pauses automatically when the browser tab is hidden (reducing I2C traffic and power use) and refreshes immediately when the tab becomes visible again.

## Historical curves

- Reads the server-configured `logging.file` JSONL log. The page shows the configured logging interval and matched vs returned point counts.
- **Time ranges**: presets for 1 hour, 6 hours, 24 hours (default), 7 days, and 30 days, plus a Custom start/end picker with inline validation errors. Includes a manual Reload history button and an optional Auto-update toggle (piggybacks on live polls with a minimum gap guard).
- LTTB downsampling and scan-cap truncation are indicated in the meta line when active.
- If `logging.file` is unset, the history section shows a friendly explanation with config and CLI examples while live readings and live curves continue to work.

## Chinese/English and light/dark themes

- The `中文 | EN` switch translates every label, metric name, chart title, and tooltip. The theme button toggles between light and dark themes (native dropdowns, datetime pickers, and scrollbars follow `color-scheme` too).
- On the first visit with no saved preference, language defaults to Chinese when the browser language starts with `zh` (English otherwise) and theme follows the system `prefers-color-scheme`.
- Preferences are saved in `localStorage` (keys prefixed with `sensor-nexus.ui.`: language, theme, refresh interval, live window, history range, selected sensor) and restored on reload. If storage is unavailable, preferences simply apply to the current page session.
- Text colors meet WCAG AA 4.5:1 contrast and animations respect `prefers-reduced-motion`.
