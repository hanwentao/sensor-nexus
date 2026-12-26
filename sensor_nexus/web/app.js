(function () {
  "use strict";

  /* ------------------------------------------------------------------ *
   * Icons (inline SVG, no external assets or emoji icons)
   * ------------------------------------------------------------------ */

  function svgIcon(paths, extra) {
    return (
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"' +
      (extra || "") +
      ">" +
      paths +
      "</svg>"
    );
  }

  const ICONS = {
    thermometer: svgIcon(
      '<path d="M14 14.76V3.5a2.5 2.5 0 0 0-5 0v11.26a4.5 4.5 0 1 0 5 0z"/>'
    ),
    droplet: svgIcon(
      '<path d="M12 22a7 7 0 0 0 7-7c0-2-1-3.9-3-5.5s-3.5-4-4-6.5c-.5 2.5-2 4.9-4 6.5C6 11.1 5 13 5 15a7 7 0 0 0 7 7z"/>'
    ),
    gauge: svgIcon(
      '<path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>'
    ),
    mountain: svgIcon(
      '<path d="m8 3 4 8 5-5 5 15H2L8 3z"/>'
    ),
    activity: svgIcon(
      '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>'
    ),
    pause: svgIcon('<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>'),
    play: svgIcon('<polygon points="6 3 20 12 6 21 6 3"/>'),
    refresh: svgIcon(
      '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>' +
      '<path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>'
    ),
    sun: svgIcon(
      '<circle cx="12" cy="12" r="4"/>' +
      '<path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>'
    ),
    moon: svgIcon('<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>'),
    database: svgIcon(
      '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5V19A9 3 0 0 0 21 19V5"/><path d="M3 12A9 3 0 0 0 21 12"/>'
    ),
    clock: svgIcon('<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>'),
  };

  /* ------------------------------------------------------------------ *
   * Metric metadata and i18n
   * ------------------------------------------------------------------ */

  const METRIC_META = {
    temperature_c: {
      unit: "°C",
      decimals: 2,
      order: 1,
      labelKey: "metricTemperature",
      accent: "accent-temperature_c",
      dot: "dot-temperature_c",
      icon: "thermometer",
      cssVar: "--metric-temp",
    },
    humidity_percent: {
      unit: "%RH",
      decimals: 1,
      order: 2,
      labelKey: "metricHumidity",
      accent: "accent-humidity_percent",
      dot: "dot-humidity_percent",
      icon: "droplet",
      cssVar: "--metric-hum",
    },
    pressure_hpa: {
      unit: "hPa",
      decimals: 2,
      order: 3,
      labelKey: "metricPressure",
      accent: "accent-pressure_hpa",
      dot: "dot-pressure_hpa",
      icon: "gauge",
      cssVar: "--metric-press",
    },
    pressure_sea_level_hpa: {
      unit: "hPa",
      decimals: 2,
      order: 4,
      labelKey: "metricSeaLevelPressure",
      accent: "accent-pressure_sea_level_hpa",
      dot: "dot-pressure_sea_level_hpa",
      icon: "mountain",
      cssVar: "--metric-slp",
    },
  };

  const DEFAULT_METRICS = ["temperature_c", "humidity_percent", "pressure_hpa"];

  function metricMeta(key) {
    if (METRIC_META[key]) {
      return METRIC_META[key];
    }
    return {
      unit: "",
      decimals: 2,
      order: 50,
      labelKey: null,
      fallbackLabel: key.replace(/_/g, " "),
      accent: "accent-other",
      dot: "dot-other",
      icon: "activity",
      cssVar: "--metric-other",
    };
  }

  const MESSAGES = {
    zh: {
      appSubtitle: "环境监测仪表盘",
      documentTitle: "Sensor Nexus · 环境监测仪表盘",
      sensorLabel: "传感器",
      refreshIntervalLabel: "实时更新间隔",
      refreshOption: "{sec} 秒",
      pause: "暂停",
      resume: "继续",
      refreshNow: "立即刷新",
      refreshing: "正在刷新…",
      statusOnline: "在线",
      statusPaused: "已暂停",
      statusError: "读取异常",
      statusOffline: "连接中断",
      statusLoading: "正在连接",
      nextUpdateIn: "下次更新 {sec}s",
      autoUpdatePaused: "自动更新已暂停",
      currentTitle: "当前读数",
      historyTitle: "历史曲线",
      lastUpdateLabel: "最后更新",
      neverUpdated: "尚无成功读数",
      lastKnownTag: "最后已知值",
      vsLast: "较上次",
      waitingFirst: "等待首次读数…",
      metricTemperature: "温度",
      metricHumidity: "湿度",
      metricPressure: "气压",
      metricSeaLevelPressure: "海平面气压",
      logEnabledYes: "参与落盘",
      logEnabledNo: "不参与落盘",
      readErrorBanner: "读取失败：{error}（当前显示最后一次成功读数）",
      readErrorBannerNoData: "读取失败：{error}",
      networkErrorBanner: "无法连接 Sensor Nexus 服务：{error}",
      liveTitle: "实时变化曲线",
      liveSubtitle: "按当前更新间隔轮询实时读数并绘制，悬停或触摸图表可查看数值",
      windowLabel: "时间窗口",
      liveWindowGroupLabel: "实时曲线时间窗口",
      historyRangeGroupLabel: "历史曲线时间范围",
      historyRangeShort1: "1 小时",
      historyRangeShort6: "6 小时",
      historyRangeShort24: "24 小时",
      historyRangeShort168: "7 天",
      historyRangeShort720: "30 天",
      customRange: "自定义",
      rangeStart: "开始时间",
      rangeEnd: "结束时间",
      applyRange: "应用",
      reloadHistory: "刷新历史",
      autoRefreshHistory: "自动更新",
      rangeErrorInvalid: "请填写有效的开始和结束时间。",
      rangeErrorOrder: "开始时间必须早于结束时间。",
      rangeErrorSpan: "时间跨度不能超过 366 天。",
      historyLoading: "正在读取日志历史…",
      historySourceEnabled: "数据来自服务配置的 JSONL 落盘日志",
      historySourceDisabled: "历史数据来自 JSONL 落盘日志（当前未启用）",
      historyMetaInterval: "落盘间隔 {sec}s",
      historyMetaPoints: "显示 {shown} 点 · 匹配 {total} 条记录",
      historyMetaRange: "时间范围 {start} ~ {end}",
      historyMetaAuto: "自动更新已开启",
      historyMetaTruncated: "日志文件较大，已截断部分早期数据；缩小时间范围可查看完整记录",
      historyMetaDownsampled: "数据点较多，已按曲线形态抽稀显示以保留趋势",
      logDisabledTitle: "未启用数据落盘，暂无历史日志可读",
      logDisabledDesc: "历史曲线读取服务配置的 JSONL 落盘文件（logging.file）。当前读数和实时变化曲线不受影响。",
      logDisabledConfigHint: "在配置文件 config.json 中设置（重启服务后生效）：",
      logDisabledCliHint: "或启动时传入命令行参数（并重启服务）：",
      historyEmptyTitle: "所选时间范围内暂无历史记录",
      historyEmptyDesc: "落盘线程按设定间隔写入日志；如果落盘间隔较长，可扩大时间范围或稍后点击“刷新历史”。",
      historyLoadError: "读取历史日志失败：{error}",
      chartMin: "最低",
      chartAvg: "均值",
      chartMax: "最高",
      chartNoData: "暂无数据，等待采样…",
      chartSinglePoint: "已采集 1 个采样点，继续更新中",
      chartAriaLabel: "{metric}变化曲线，共 {count} 个数据点",
      themeLight: "浅色",
      themeDark: "深色",
      themeSwitchToDark: "切换为深色主题",
      themeSwitchToLight: "切换为浅色主题",
      footerNote: "纯本地离线渲染，不依赖外部网络资源",
    },
    en: {
      appSubtitle: "Environmental Monitoring Dashboard",
      documentTitle: "Sensor Nexus · Dashboard",
      sensorLabel: "Sensor",
      refreshIntervalLabel: "Refresh interval",
      refreshOption: "{sec} s",
      pause: "Pause",
      resume: "Resume",
      refreshNow: "Refresh now",
      refreshing: "Refreshing…",
      statusOnline: "Online",
      statusPaused: "Paused",
      statusError: "Read error",
      statusOffline: "Disconnected",
      statusLoading: "Connecting",
      nextUpdateIn: "Next update in {sec}s",
      autoUpdatePaused: "Auto-refresh is paused",
      currentTitle: "Current Readings",
      historyTitle: "Historical Trends",
      lastUpdateLabel: "Last updated",
      neverUpdated: "No successful reading yet",
      lastKnownTag: "last known",
      vsLast: "vs last",
      waitingFirst: "Waiting for first reading…",
      metricTemperature: "Temperature",
      metricHumidity: "Humidity",
      metricPressure: "Pressure",
      metricSeaLevelPressure: "Sea-level pressure",
      logEnabledYes: "logged to file",
      logEnabledNo: "file logging off",
      readErrorBanner: "Read failed: {error} (showing last successful reading)",
      readErrorBannerNoData: "Read failed: {error}",
      networkErrorBanner: "Cannot reach Sensor Nexus server: {error}",
      liveTitle: "Live Trends",
      liveSubtitle: "Plotted from live polls at the selected interval. Hover or touch a chart to inspect values.",
      windowLabel: "Window",
      liveWindowGroupLabel: "Live chart time window",
      historyRangeGroupLabel: "History time range",
      historyRangeShort1: "1h",
      historyRangeShort6: "6h",
      historyRangeShort24: "24h",
      historyRangeShort168: "7d",
      historyRangeShort720: "30d",
      customRange: "Custom",
      rangeStart: "Start time",
      rangeEnd: "End time",
      applyRange: "Apply",
      reloadHistory: "Reload history",
      autoRefreshHistory: "Auto-update",
      rangeErrorInvalid: "Please enter valid start and end times.",
      rangeErrorOrder: "Start time must be earlier than end time.",
      rangeErrorSpan: "Time span cannot exceed 366 days.",
      historyLoading: "Loading history from log…",
      historySourceEnabled: "Loaded from the server’s configured JSONL log file",
      historySourceDisabled: "History comes from the JSONL log file (currently disabled)",
      historyMetaInterval: "Log interval {sec}s",
      historyMetaPoints: "Showing {shown} points · {total} matched records",
      historyMetaRange: "Range {start} to {end}",
      historyMetaAuto: "Auto-update on",
      historyMetaTruncated: "Log is large; older data in this range was truncated. Narrow the time range for complete records.",
      historyMetaDownsampled: "Many points matched; curves were downsampled to preserve shape.",
      logDisabledTitle: "File logging is not enabled",
      logDisabledDesc: "Historical charts read the server’s JSONL log file (logging.file). Live readings and live charts work without it.",
      logDisabledConfigHint: "Set in config.json (restart the service to apply):",
      logDisabledCliHint: "Or pass on the command line (and restart the service):",
      historyEmptyTitle: "No historical records in the selected range",
      historyEmptyDesc: "The logger writes at its configured interval. Try a wider time range or click “Reload history” later.",
      historyLoadError: "Failed to load history: {error}",
      chartMin: "Min",
      chartAvg: "Avg",
      chartMax: "Max",
      chartNoData: "No data yet…",
      chartSinglePoint: "1 sample collected, updating…",
      chartAriaLabel: "{metric} trend chart, {count} data points",
      themeLight: "Light",
      themeDark: "Dark",
      themeSwitchToDark: "Switch to dark theme",
      themeSwitchToLight: "Switch to light theme",
      footerNote: "Rendered locally in your browser with zero external assets",
    },
  };

  const REFRESH_OPTIONS = [1, 2, 5, 10, 15, 30, 60, 300];
  const LIVE_WINDOW_OPTIONS = [
    { min: 5, zh: "5分", en: "5m" },
    { min: 15, zh: "15分", en: "15m" },
    { min: 30, zh: "30分", en: "30m" },
    { min: 60, zh: "1小时", en: "1h" },
    { min: 120, zh: "2小时", en: "2h" },
  ];
  const HISTORY_RANGE_OPTIONS = [1, 6, 24, 168, 720];
  const MAX_HISTORY_HOURS = 24 * 366;

  /* ------------------------------------------------------------------ *
   * Storage & formatting helpers
   * ------------------------------------------------------------------ */

  const STORAGE_PREFIX = "sensor-nexus.ui.";

  function storageGet(key) {
    try {
      return window.localStorage.getItem(STORAGE_PREFIX + key);
    } catch (_err) {
      return null;
    }
  }

  function storageSet(key, value) {
    try {
      window.localStorage.setItem(STORAGE_PREFIX + key, value);
    } catch (_err) {
      /* Storage disabled or full: preferences simply stay in memory. */
    }
  }

  function detectInitialLang() {
    const saved = storageGet("lang");
    if (saved === "zh" || saved === "en") {
      return saved;
    }
    const nav = (navigator.languages && navigator.languages[0]) || navigator.language || "zh";
    return String(nav).toLowerCase().indexOf("zh") === 0 ? "zh" : "en";
  }

  function detectInitialTheme() {
    const saved = storageGet("theme");
    if (saved === "light" || saved === "dark") {
      return saved;
    }
    if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      return "dark";
    }
    return "light";
  }

  function clampNumber(value, fallback, min, max) {
    if (value === null || value === undefined || value === "") {
      return fallback;
    }
    const num = Number(value);
    if (!Number.isFinite(num)) {
      return fallback;
    }
    return Math.min(max, Math.max(min, num));
  }

  const initialRefresh = clampNumber(storageGet("refreshInterval"), 5, 1, 3600);
  const initialLiveWindow = clampNumber(storageGet("liveWindowMin"), 15, 1, 120);

  const state = {
    lang: detectInitialLang(),
    theme: detectInitialTheme(),
    sensors: [],
    activeSensor: storageGet("selectedSensor") || null,
    lastReadings: {},
    prevValues: {},
    readErrors: {},
    networkError: null,
    liveBuffers: {},
    refreshIntervalSec: initialRefresh,
    paused: false,
    liveWindowMin: initialLiveWindow,
    historyRangeHours: clampNumber(storageGet("historyRangeHours"), 24, 1, MAX_HISTORY_HOURS),
    historyCustom: null,
    historyAutoRefresh: false,
    historyData: null,
    historyLoading: false,
    historyDirty: false,
    historyError: null,
    lastHistoryLoadedAt: 0,
    hiddenLiveMetrics: new Set(),
    hiddenHistoryMetrics: new Set(),
    pollInFlight: false,
    pollTimer: null,
    nextPollAt: 0,
    abortController: null,
    started: false,
  };

  function t(key, vars) {
    const table = MESSAGES[state.lang] || MESSAGES.zh;
    let text = Object.prototype.hasOwnProperty.call(table, key) ? table[key] : MESSAGES.zh[key] || key;
    if (vars) {
      Object.keys(vars).forEach(function (name) {
        text = text.replace(new RegExp("\\{" + name + "\\}", "g"), String(vars[name]));
      });
    }
    return text;
  }

  function pad2(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function formatHMS(ms) {
    const d = new Date(ms);
    return pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds());
  }

  function formatDateTimeLocal(ms, withSeconds) {
    const d = new Date(ms);
    const base =
      d.getFullYear() +
      "-" +
      pad2(d.getMonth() + 1) +
      "-" +
      pad2(d.getDate()) +
      " " +
      pad2(d.getHours()) +
      ":" +
      pad2(d.getMinutes());
    return withSeconds ? base + ":" + pad2(d.getSeconds()) : base;
  }

  function toDatetimeLocalInputValue(ms) {
    return formatDateTimeLocal(ms, true).replace(" ", "T");
  }

  function formatAxisTime(ms, spanMs) {
    const d = new Date(ms);
    if (spanMs > 5 * 86400000) {
      return pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
    }
    if (spanMs > 86400000) {
      return (
        pad2(d.getMonth() + 1) +
        "-" +
        pad2(d.getDate()) +
        " " +
        pad2(d.getHours()) +
        ":" +
        pad2(d.getMinutes())
      );
    }
    return pad2(d.getHours()) + ":" + pad2(d.getMinutes());
  }

  function formatMetricValue(value, decimals) {
    if (typeof value !== "number" || !Number.isFinite(value)) {
      return "--";
    }
    return value.toFixed(decimals);
  }

  function metricLabel(key) {
    const meta = metricMeta(key);
    return meta.labelKey ? t(meta.labelKey) : meta.fallbackLabel;
  }

  function parseReadingTs(reading) {
    const parsed = Date.parse(reading && reading.timestamp);
    return Number.isFinite(parsed) ? parsed : Date.now();
  }

  function el(id) {
    return document.getElementById(id);
  }

  /* ------------------------------------------------------------------ *
   * Scale & chart helpers
   * ------------------------------------------------------------------ */

  function niceScale(minVal, maxVal, metricKey) {
    if (!Number.isFinite(minVal) || !Number.isFinite(maxVal)) {
      return { min: 0, max: 1, step: 0.2, ticks: [0, 0.2, 0.4, 0.6, 0.8, 1] };
    }
    if (minVal === maxVal) {
      const pad = Math.max(Math.abs(minVal) * 0.005, metricKey === "pressure_hpa" || metricKey === "pressure_sea_level_hpa" ? 1 : 0.5);
      minVal -= pad;
      maxVal += pad;
    } else {
      const span = maxVal - minVal;
      minVal -= span * 0.08;
      maxVal += span * 0.08;
    }
    const span = maxVal - minVal;
    const rawStep = span / 4;
    const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
    const norm = rawStep / mag;
    let niceNorm = 10;
    if (norm <= 1) niceNorm = 1;
    else if (norm <= 2) niceNorm = 2;
    else if (norm <= 2.5) niceNorm = 2.5;
    else if (norm <= 5) niceNorm = 5;
    const step = niceNorm * mag;
    let niceMin = Math.floor(minVal / step) * step;
    let niceMax = Math.ceil(maxVal / step) * step;

    if (metricKey === "humidity_percent") {
      niceMin = Math.max(0, niceMin);
      niceMax = Math.min(100, niceMax);
      if (niceMax - niceMin < step) {
        niceMax = Math.min(100, niceMin + step);
        niceMin = Math.max(0, niceMax - step);
      }
    }

    const ticks = [];
    for (let v = niceMin; v <= niceMax + step * 1e-6; v += step) {
      ticks.push(Math.abs(v) < step * 1e-6 ? 0 : Number(v.toFixed(8)));
    }
    return { min: niceMin, max: niceMax, step: step, ticks: ticks };
  }

  function stepDecimals(step) {
    let decimals = 0;
    while (decimals < 4 && Math.abs(step - Number(step.toFixed(decimals))) > 1e-9) {
      decimals += 1;
    }
    return decimals;
  }

  const TIME_STEPS_MS = [
    1000, 2000, 5000, 10000, 15000, 30000,
    60000, 120000, 300000, 600000, 900000, 1800000,
    3600000, 7200000, 10800000, 21600000, 43200000,
    86400000, 172800000, 604800000, 1209600000, 2592000000,
  ];

  function niceTimeTicks(x0, x1, targetCount) {
    const span = Math.max(1, x1 - x0);
    let step = TIME_STEPS_MS[TIME_STEPS_MS.length - 1];
    for (let i = 0; i < TIME_STEPS_MS.length; i++) {
      if (span / TIME_STEPS_MS[i] <= targetCount) {
        step = TIME_STEPS_MS[i];
        break;
      }
    }
    const ticks = [];
    const first = Math.ceil(x0 / step) * step;
    for (let t = first; t <= x1 && ticks.length < 20; t += step) {
      ticks.push(t);
    }
    return ticks;
  }

  function median(values) {
    if (!values.length) {
      return 0;
    }
    const sorted = values.slice().sort(function (a, b) {
      return a - b;
    });
    const mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  }

  function hexOrColorWithAlpha(color, alpha) {
    const hex = String(color || "").trim();
    if (/^#[0-9a-fA-F]{6}$/.test(hex)) {
      const r = parseInt(hex.slice(1, 3), 16);
      const g = parseInt(hex.slice(3, 5), 16);
      const b = parseInt(hex.slice(5, 7), 16);
      return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
    }
    return alpha < 0.1 ? "rgba(13,148,136,0.05)" : "rgba(13,148,136,0.18)";
  }

  /* ------------------------------------------------------------------ *
   * MetricChart: a single-metric HiDPI canvas chart with hover & keyboard
   * ------------------------------------------------------------------ */

  class MetricChart {
    constructor(metricKey) {
      this.metric = metricKey;
      this.points = [];
      this.domainX = [Date.now() - 600000, Date.now()];
      this.hoverIndex = -1;
      this.layout = { left: 52, right: 14, top: 12, bottom: 28, width: 0, height: 0 };
      this.buildDom();
      this.bindEvents();
    }

    buildDom() {
      const meta = metricMeta(this.metric);
      const card = document.createElement("article");
      card.className = "chart-card";

      const head = document.createElement("div");
      head.className = "chart-card-head";
      const titleWrap = document.createElement("div");
      titleWrap.className = "chart-title-wrap";
      const dot = document.createElement("span");
      dot.className = "chart-dot " + meta.dot;
      dot.setAttribute("aria-hidden", "true");
      this.titleEl = document.createElement("h3");
      this.titleEl.className = "chart-title";
      titleWrap.appendChild(dot);
      titleWrap.appendChild(this.titleEl);

      this.latestEl = document.createElement("span");
      this.latestEl.className = "chart-latest";
      head.appendChild(titleWrap);
      head.appendChild(this.latestEl);

      this.statsEl = document.createElement("div");
      this.statsEl.className = "chart-stats";

      this.wrap = document.createElement("div");
      this.wrap.className = "chart-canvas-wrap";
      this.wrap.tabIndex = 0;
      this.canvas = document.createElement("canvas");
      this.ctx = this.canvas.getContext("2d");

      this.tooltip = document.createElement("div");
      this.tooltip.className = "chart-tooltip";
      this.tooltip.hidden = true;
      this.tooltipTime = document.createElement("div");
      this.tooltipTime.className = "chart-tooltip-time";
      this.tooltipValue = document.createElement("div");
      this.tooltipValue.className = "chart-tooltip-value";
      this.tooltip.appendChild(this.tooltipTime);
      this.tooltip.appendChild(this.tooltipValue);

      this.emptyOverlay = document.createElement("div");
      this.emptyOverlay.className = "chart-empty-overlay";
      this.emptyOverlay.hidden = true;

      this.wrap.appendChild(this.canvas);
      this.wrap.appendChild(this.tooltip);
      this.wrap.appendChild(this.emptyOverlay);
      card.appendChild(head);
      card.appendChild(this.statsEl);
      card.appendChild(this.wrap);
      this.root = card;

      this.resizeObserver = new ResizeObserver(() => {
        this.draw();
      });
      this.resizeObserver.observe(this.wrap);
    }

    bindEvents() {
      this.canvas.addEventListener("pointermove", (ev) => {
        if (!this.points.length) {
          return;
        }
        const rect = this.canvas.getBoundingClientRect();
        const mx = ev.clientX - rect.left;
        const { left, width } = this.layout;
        const plotW = Math.max(1, width - left - this.layout.right);
        const x0 = this.domainX[0];
        const x1 = this.domainX[1];
        const targetTs = x0 + ((mx - left) / plotW) * (x1 - x0);
        const idx = this.findNearestIndex(targetTs);
        this.hoverIndex = idx;
        this.draw();
        this.updateTooltip();
      });

      const clearHover = () => {
        if (this.hoverIndex !== -1 || !this.tooltip.hidden) {
          this.hoverIndex = -1;
          this.tooltip.hidden = true;
          this.draw();
        }
      };
      this.canvas.addEventListener("pointerleave", clearHover);
      this.wrap.addEventListener("blur", clearHover);

      this.wrap.addEventListener("keydown", (ev) => {
        if (!this.points.length) {
          return;
        }
        const last = this.points.length - 1;
        if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") {
          ev.preventDefault();
          if (this.hoverIndex < 0) {
            this.hoverIndex = ev.key === "ArrowRight" ? 0 : last;
          } else {
            this.hoverIndex = Math.max(0, Math.min(last, this.hoverIndex + (ev.key === "ArrowRight" ? 1 : -1)));
          }
          this.draw();
          this.updateTooltip();
        } else if (ev.key === "Home" || ev.key === "End") {
          ev.preventDefault();
          this.hoverIndex = ev.key === "Home" ? 0 : last;
          this.draw();
          this.updateTooltip();
        } else if (ev.key === "Escape") {
          clearHover();
        }
      });
    }

    findNearestIndex(targetTs) {
      const pts = this.points;
      let lo = 0;
      let hi = pts.length - 1;
      while (lo < hi) {
        const mid = (lo + hi) >> 1;
        if (pts[mid].ts < targetTs) {
          lo = mid + 1;
        } else {
          hi = mid;
        }
      }
      if (lo > 0 && Math.abs(pts[lo - 1].ts - targetTs) < Math.abs(pts[lo].ts - targetTs)) {
        return lo - 1;
      }
      return lo;
    }

    setData(points, domainX) {
      this.points = points.filter(function (p) {
        return Number.isFinite(p.ts) && Number.isFinite(p.value);
      });
      if (this.domainX[0] !== domainX[0] || this.domainX[1] !== domainX[1]) {
        this.domainX = domainX.slice();
      }
      if (this.hoverIndex >= this.points.length) {
        this.hoverIndex = this.points.length - 1;
      }
      this.renderHeader();
      this.draw();
      if (this.hoverIndex >= 0) {
        this.updateTooltip();
      }
    }

    renderHeader() {
      const meta = metricMeta(this.metric);
      const label = metricLabel(this.metric);
      this.titleEl.textContent = label + (meta.unit ? " (" + meta.unit + ")" : "");
      const vals = this.points.map(function (p) {
        return p.value;
      });

      if (!vals.length) {
        this.latestEl.textContent = "--";
        this.statsEl.textContent = "";
        this.emptyOverlay.hidden = false;
        this.emptyOverlay.textContent = t("chartNoData");
        this.wrap.setAttribute("aria-label", t("chartAriaLabel", { metric: label, count: 0 }));
        return;
      }

      this.emptyOverlay.hidden = true;
      if (this.points.length === 1) {
        this.latestEl.textContent = formatMetricValue(vals[0], meta.decimals) + (meta.unit ? " " + meta.unit : "");
        this.statsEl.textContent = t("chartSinglePoint");
        this.wrap.setAttribute("aria-label", t("chartAriaLabel", { metric: label, count: 1 }));
        return;
      }

      let minV = vals[0];
      let maxV = vals[0];
      let sum = 0;
      for (let i = 0; i < vals.length; i++) {
        if (vals[i] < minV) minV = vals[i];
        if (vals[i] > maxV) maxV = vals[i];
        sum += vals[i];
      }
      const avgV = sum / vals.length;
      const lastVal = vals[vals.length - 1];
      this.latestEl.textContent = formatMetricValue(lastVal, meta.decimals) + (meta.unit ? " " + meta.unit : "");
      this.statsEl.textContent =
        t("chartMin") + " " + formatMetricValue(minV, meta.decimals) +
        "  ·  " + t("chartAvg") + " " + formatMetricValue(avgV, meta.decimals) +
        "  ·  " + t("chartMax") + " " + formatMetricValue(maxV, meta.decimals);

      this.wrap.setAttribute("aria-label", t("chartAriaLabel", { metric: label, count: this.points.length }));
    }

    draw() {
      const wrapRect = this.wrap.getBoundingClientRect();
      const w = Math.floor(wrapRect.width);
      const h = Math.floor(wrapRect.height);
      if (w <= 0 || h <= 0) {
        return;
      }
      const dpr = window.devicePixelRatio || 1;
      const targetW = Math.round(w * dpr);
      const targetH = Math.round(h * dpr);
      if (this.canvas.width !== targetW || this.canvas.height !== targetH) {
        this.canvas.width = targetW;
        this.canvas.height = targetH;
      }
      const ctx = this.ctx;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      const docStyles = getComputedStyle(document.documentElement);
      const meta = metricMeta(this.metric);
      const lineColor = docStyles.getPropertyValue(meta.cssVar).trim() || "#0d9488";
      const surfaceColor = docStyles.getPropertyValue("--surface").trim() || "#ffffff";
      const gridColor = docStyles.getPropertyValue("--chart-grid").trim() || "#e2e8f0";
      const axisColor = docStyles.getPropertyValue("--chart-axis").trim() || "#475569";
      const crossColor = docStyles.getPropertyValue("--chart-crosshair").trim() || "#64748b";
      const fontFamily = getComputedStyle(document.body).fontFamily || "sans-serif";
      ctx.font = "11px " + fontFamily;

      let minV = Infinity;
      let maxV = -Infinity;
      const x0 = this.domainX[0];
      const x1 = Math.max(x0 + 1, this.domainX[1]);
      for (let i = 0; i < this.points.length; i++) {
        const p = this.points[i];
        if (p.ts < x0 || p.ts > x1) continue;
        if (p.value < minV) minV = p.value;
        if (p.value > maxV) maxV = p.value;
      }
      if (!Number.isFinite(minV)) {
        for (let i = 0; i < this.points.length; i++) {
          if (this.points[i].value < minV) minV = this.points[i].value;
          if (this.points[i].value > maxV) maxV = this.points[i].value;
        }
      }

      const scale = niceScale(Number.isFinite(minV) ? minV : 0, Number.isFinite(maxV) ? maxV : 1, this.metric);
      const decimals = stepDecimals(scale.step);
      let maxTickW = 0;
      for (let i = 0; i < scale.ticks.length; i++) {
        maxTickW = Math.max(maxTickW, ctx.measureText(scale.ticks[i].toFixed(decimals)).width);
      }

      const left = Math.max(46, Math.ceil(maxTickW) + 12);
      const right = 14;
      const top = 12;
      const bottom = 28;
      const plotW = Math.max(1, w - left - right);
      const plotH = Math.max(1, h - top - bottom);
      this.layout = { left: left, right: right, top: top, bottom: bottom, width: w, height: h };

      const xFor = (ts) => left + ((ts - x0) / (x1 - x0)) * plotW;
      const yFor = (val) => top + (1 - (val - scale.min) / (scale.max - scale.min || 1)) * plotH;

      // Grid and Y axis labels
      ctx.strokeStyle = gridColor;
      ctx.fillStyle = axisColor;
      ctx.lineWidth = 1;
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      for (let i = 0; i < scale.ticks.length; i++) {
        const val = scale.ticks[i];
        const y = Math.round(yFor(val)) + 0.5;
        ctx.beginPath();
        ctx.moveTo(left, y);
        ctx.lineTo(left + plotW, y);
        ctx.stroke();
        ctx.fillText(val.toFixed(decimals), left - 8, y);
      }

      // X axis ticks aligned to natural clock boundaries (skip overlapping labels)
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      const spanMs = x1 - x0;
      const targetXLabels = Math.max(2, Math.min(6, Math.floor(plotW / 95)));
      const timeTicks = niceTimeTicks(x0, x1, targetXLabels);
      let lastLabelEnd = -Infinity;
      for (let i = 0; i < timeTicks.length; i++) {
        const ts = timeTicks[i];
        const text = formatAxisTime(ts, spanMs);
        const tw = ctx.measureText(text).width;
        const px = xFor(ts);
        const cx = Math.max(left + tw / 2, Math.min(left + plotW - tw / 2, px));
        if (cx - tw / 2 < lastLabelEnd + 12 || cx - tw / 2 < left - 2) {
          continue;
        }
        if (cx + tw / 2 > left + plotW + 4) {
          continue;
        }
        lastLabelEnd = cx + tw / 2;
        const gx = Math.round(px) + 0.5;
        ctx.strokeStyle = gridColor;
        ctx.beginPath();
        ctx.moveTo(gx, top);
        ctx.lineTo(gx, top + plotH);
        ctx.stroke();
        ctx.fillStyle = axisColor;
        ctx.fillText(text, cx, top + plotH + 8);
      }

      if (!this.points.length) {
        return;
      }

      // Build continuous segments inside (and slightly around) visible x window.
      const marginTs = spanMs * 0.05;
      const visiblePts = this.points.filter(function (p) {
        return p.ts >= x0 - marginTs && p.ts <= x1 + marginTs;
      });
      const deltas = [];
      for (let i = 1; i < visiblePts.length; i++) {
        const d = visiblePts[i].ts - visiblePts[i - 1].ts;
        if (d > 0) deltas.push(d);
      }
      const medDt = median(deltas);
      const gapLimit = medDt > 0 ? Math.max(medDt * 6, spanMs * 0.12) : spanMs * 0.12;

      const segments = [];
      let currentSeg = [];
      for (let i = 0; i < visiblePts.length; i++) {
        const p = visiblePts[i];
        if (i > 0 && p.ts - visiblePts[i - 1].ts > gapLimit && currentSeg.length) {
          segments.push(currentSeg);
          currentSeg = [];
        }
        currentSeg.push(p);
      }
      if (currentSeg.length) {
        segments.push(currentSeg);
      }

      ctx.save();
      ctx.beginPath();
      ctx.rect(left, top, plotW, plotH);
      ctx.clip();

      for (let s = 0; s < segments.length; s++) {
        const seg = segments[s];
        if (!seg.length) continue;

        // Area gradient fill for multi-point segments
        if (seg.length >= 2) {
          const grad = ctx.createLinearGradient(0, top, 0, top + plotH);
          grad.addColorStop(0, hexOrColorWithAlpha(lineColor, 0.2));
          grad.addColorStop(1, hexOrColorWithAlpha(lineColor, 0.01));
          ctx.beginPath();
          ctx.moveTo(xFor(seg[0].ts), top + plotH);
          for (let i = 0; i < seg.length; i++) {
            ctx.lineTo(xFor(seg[i].ts), yFor(seg[i].value));
          }
          ctx.lineTo(xFor(seg[seg.length - 1].ts), top + plotH);
          ctx.closePath();
          ctx.fillStyle = grad;
          ctx.fill();
        }

        // Line
        ctx.beginPath();
        for (let i = 0; i < seg.length; i++) {
          const px = xFor(seg[i].ts);
          const py = yFor(seg[i].value);
          if (i === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.strokeStyle = lineColor;
        ctx.lineWidth = 2;
        ctx.lineJoin = "round";
        ctx.lineCap = "round";
        ctx.stroke();

        // Point dots when sparse
        if (visiblePts.length <= 36) {
          ctx.fillStyle = lineColor;
          for (let i = 0; i < seg.length; i++) {
            ctx.beginPath();
            ctx.arc(xFor(seg[i].ts), yFor(seg[i].value), 3, 0, Math.PI * 2);
            ctx.fill();
          }
        }
      }

      // Highlight last point in domain
      const inDomain = this.points.filter(function (p) {
        return p.ts >= x0 && p.ts <= x1;
      });
      if (inDomain.length) {
        const lastP = inDomain[inDomain.length - 1];
        const lx = xFor(lastP.ts);
        const ly = yFor(lastP.value);
        ctx.beginPath();
        ctx.arc(lx, ly, 4, 0, Math.PI * 2);
        ctx.fillStyle = lineColor;
        ctx.fill();
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = surfaceColor;
        ctx.stroke();
      }

      // Hover crosshair
      if (this.hoverIndex >= 0 && this.hoverIndex < this.points.length) {
        const hp = this.points[this.hoverIndex];
        if (hp.ts >= x0 && hp.ts <= x1) {
          const hx = xFor(hp.ts);
          const hy = yFor(hp.value);
          ctx.save();
          ctx.setLineDash([4, 4]);
          ctx.strokeStyle = crossColor;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(Math.round(hx) + 0.5, top);
          ctx.lineTo(Math.round(hx) + 0.5, top + plotH);
          ctx.stroke();
          ctx.restore();

          ctx.beginPath();
          ctx.arc(hx, hy, 5.5, 0, Math.PI * 2);
          ctx.fillStyle = lineColor;
          ctx.fill();
          ctx.beginPath();
          ctx.arc(hx, hy, 2.5, 0, Math.PI * 2);
          ctx.fillStyle = surfaceColor;
          ctx.fill();
        }
      }

      ctx.restore();
    }

    updateTooltip() {
      if (this.hoverIndex < 0 || this.hoverIndex >= this.points.length) {
        this.tooltip.hidden = true;
        return;
      }
      const p = this.points[this.hoverIndex];
      if (p.ts < this.domainX[0] || p.ts > this.domainX[1]) {
        this.tooltip.hidden = true;
        return;
      }
      const meta = metricMeta(this.metric);
      this.tooltipTime.textContent = formatDateTimeLocal(p.ts, true);
      this.tooltipValue.textContent =
        metricLabel(this.metric) + ": " + formatMetricValue(p.value, meta.decimals) + (meta.unit ? " " + meta.unit : "");
      this.tooltip.hidden = false;

      const { left, width } = this.layout;
      const plotW = Math.max(1, width - left - this.layout.right);
      const px = left + ((p.ts - this.domainX[0]) / Math.max(1, this.domainX[1] - this.domainX[0])) * plotW;
      const tipW = this.tooltip.offsetWidth || 150;
      const wrapW = this.wrap.clientWidth || width;
      let tipLeft = px + 14;
      if (tipLeft + tipW > wrapW - 4) {
        tipLeft = px - tipW - 14;
      }
      tipLeft = Math.max(4, Math.min(wrapW - tipW - 4, tipLeft));
      this.tooltip.style.left = Math.round(tipLeft) + "px";
    }
  }

  /* ------------------------------------------------------------------ *
   * DOM references
   * ------------------------------------------------------------------ */

  const dom = {};
  const cardNodes = new Map();
  const chartInstances = { live: new Map(), history: new Map() };

  function cacheDom() {
    [
      "theme-toggle", "theme-icon", "theme-label",
      "sensor-select", "refresh-select", "pause-btn", "pause-icon", "pause-label",
      "refresh-now-btn", "refresh-now-icon", "live-dot", "live-status-text", "next-update-text",
      "sensor-meta", "last-update-value", "error-banner", "current-grid",
      "live-window-group", "live-metric-chips", "live-charts",
      "history-source", "history-range-group", "custom-range-btn", "custom-range-panel",
      "range-start", "range-end", "apply-range-btn", "range-error",
      "history-reload-btn", "history-reload-icon", "history-auto-checkbox",
      "history-metric-chips", "history-meta", "history-error",
      "history-disabled", "history-disabled-icon", "history-empty", "history-empty-icon",
      "history-charts", "footer-version", "sr-announcer",
    ].forEach(function (id) {
      dom[id] = el(id);
    });
  }

  /* ------------------------------------------------------------------ *
   * Sensor & metric helpers
   * ------------------------------------------------------------------ */

  function activeSensorInfo() {
    return state.sensors.find(function (s) {
      return s.id === state.activeSensor;
    }) || null;
  }

  function sortMetrics(keys) {
    return Array.from(new Set(keys)).sort(function (a, b) {
      const ma = metricMeta(a);
      const mb = metricMeta(b);
      if (ma.order !== mb.order) return ma.order - mb.order;
      return a.localeCompare(b);
    });
  }

  function defaultMetricsForActiveSensor() {
    const info = activeSensorInfo();
    if (info && info.driver === "dht11") {
      return ["temperature_c", "humidity_percent"];
    }
    if (info && info.driver === "ds18b20") {
      return ["temperature_c"];
    }
    return DEFAULT_METRICS.slice();
  }

  function currentMetricKeys() {
    const reading = state.lastReadings[state.activeSensor];
    if (reading && reading.values && Object.keys(reading.values).length) {
      return sortMetrics(Object.keys(reading.values).filter(function (k) {
        return typeof reading.values[k] === "number" && Number.isFinite(reading.values[k]);
      }));
    }
    return defaultMetricsForActiveSensor();
  }

  function sectionMetricKeys(kind) {
    const keys = currentMetricKeys();
    const buf = state.liveBuffers[state.activeSensor];
    if (kind === "live" && buf) {
      for (let i = Math.max(0, buf.length - 5); i < buf.length; i++) {
        Object.keys(buf[i].values || {}).forEach(function (k) {
          if (!keys.includes(k)) keys.push(k);
        });
      }
    }
    if (kind === "history" && state.historyData && state.historyData.series) {
      const arr = state.historyData.series[state.activeSensor] || [];
      for (let i = 0; i < Math.min(arr.length, 50); i++) {
        Object.keys(arr[i].values || {}).forEach(function (k) {
          if (!keys.includes(k)) keys.push(k);
        });
      }
    }
    return sortMetrics(keys);
  }

  function recordLivePoint(sensorId, ts, values) {
    const clean = {};
    Object.keys(values || {}).forEach(function (k) {
      const v = values[k];
      if (typeof v === "number" && Number.isFinite(v)) {
        clean[k] = v;
      }
    });
    if (!Object.keys(clean).length) {
      return;
    }
    let buf = state.liveBuffers[sensorId];
    if (!buf) {
      buf = [];
      state.liveBuffers[sensorId] = buf;
    }
    const last = buf[buf.length - 1];
    if (last && ts <= last.ts) {
      if (ts === last.ts) {
        buf[buf.length - 1] = { ts: ts, values: Object.assign({}, last.values, clean) };
      }
    } else {
      buf.push({ ts: ts, values: clean });
    }

    const cutoff = Date.now() - 120 * 60000 - 60000;
    let firstKeep = 0;
    while (firstKeep < buf.length && buf[firstKeep].ts < cutoff) {
      firstKeep++;
    }
    if (firstKeep > 0) {
      buf.splice(0, firstKeep);
    }
    if (buf.length > 20000) {
      buf.splice(0, buf.length - 20000);
    }
  }

  /* ------------------------------------------------------------------ *
   * Renderers
   * ------------------------------------------------------------------ */

  function updateStaticTexts() {
    document.querySelectorAll("[data-i18n]").forEach(function (node) {
      node.textContent = t(node.getAttribute("data-i18n"));
    });
    document.title = t("documentTitle");
    document.documentElement.lang = state.lang === "zh" ? "zh-CN" : "en";
    document.documentElement.dataset.theme = state.theme;

    document.querySelectorAll("[data-lang]").forEach(function (btn) {
      const active = btn.getAttribute("data-lang") === state.lang;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });

    dom["live-window-group"].setAttribute("aria-label", t("liveWindowGroupLabel"));
    dom["history-range-group"].setAttribute("aria-label", t("historyRangeGroupLabel"));
  }

  function renderThemeButton() {
    const isDark = state.theme === "dark";
    dom["theme-icon"].innerHTML = isDark ? ICONS.moon : ICONS.sun;
    dom["theme-label"].textContent = isDark ? t("themeDark") : t("themeLight");
    const label = isDark ? t("themeSwitchToLight") : t("themeSwitchToDark");
    dom["theme-toggle"].setAttribute("aria-label", label);
    dom["theme-toggle"].title = label;
  }

  function renderControlLabels() {
    // Refresh interval options
    const currentVal = String(state.refreshIntervalSec);
    dom["refresh-select"].innerHTML = "";
    const options = REFRESH_OPTIONS.includes(state.refreshIntervalSec)
      ? REFRESH_OPTIONS
      : REFRESH_OPTIONS.concat([state.refreshIntervalSec]).sort(function (a, b) { return a - b; });
    options.forEach(function (sec) {
      const opt = document.createElement("option");
      opt.value = String(sec);
      opt.textContent = t("refreshOption", { sec: sec });
      dom["refresh-select"].appendChild(opt);
    });
    dom["refresh-select"].value = currentVal;

    // Live window segmented buttons
    dom["live-window-group"].innerHTML = "";
    LIVE_WINDOW_OPTIONS.forEach(function (item) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "seg-btn" + (item.min === state.liveWindowMin ? " is-active" : "");
      btn.setAttribute("aria-pressed", item.min === state.liveWindowMin ? "true" : "false");
      btn.textContent = state.lang === "zh" ? item.zh : item.en;
      btn.dataset.windowMin = String(item.min);
      dom["live-window-group"].appendChild(btn);
    });

    // History range preset buttons
    dom["history-range-group"].innerHTML = "";
    HISTORY_RANGE_OPTIONS.forEach(function (hours) {
      const active = !state.historyCustom && state.historyRangeHours === hours;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "seg-btn" + (active ? " is-active" : "");
      btn.setAttribute("aria-pressed", active ? "true" : "false");
      btn.textContent = t("historyRangeShort" + hours);
      btn.dataset.rangeHours = String(hours);
      dom["history-range-group"].appendChild(btn);
    });

    dom["pause-icon"].innerHTML = state.paused ? ICONS.play : ICONS.pause;
    dom["pause-label"].textContent = state.paused ? t("resume") : t("pause");
    dom["pause-btn"].setAttribute("aria-pressed", state.paused ? "true" : "false");
    dom["refresh-now-icon"].innerHTML = ICONS.refresh;
    dom["history-reload-icon"].innerHTML = ICONS.refresh;
    dom["history-disabled-icon"].innerHTML = ICONS.database;
    dom["history-empty-icon"].innerHTML = ICONS.clock;
    renderThemeButton();
  }

  function renderSensorSelect() {
    const select = dom["sensor-select"];
    const existing = state.activeSensor;
    select.innerHTML = "";
    state.sensors.forEach(function (s) {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = s.id;
      select.appendChild(opt);
    });
    if (existing && state.sensors.some(function (s) { return s.id === existing; })) {
      select.value = existing;
    }
  }

  function renderSensorMetaAndStatus() {
    const info = activeSensorInfo();
    if (info) {
      const parts = [];
      if (info.driver) parts.push(String(info.driver).toUpperCase());
      if (info.interface === "spi") {
        const cs = typeof info.chip_select === "number" ? info.chip_select : 0;
        parts.push("SPI " + String(info.bus) + "." + String(cs));
      } else if (info.interface === "gpio") {
        const chip = typeof info.gpio_chip === "number" ? info.gpio_chip : 0;
        if (typeof info.pin === "number") parts.push("GPIO " + String(chip) + ":" + String(info.pin));
      } else if (info.interface === "w1") {
        parts.push("1-Wire");
        if (info.rom) parts.push(String(info.rom));
      } else {
        if (info.address) parts.push(String(info.address));
        if (typeof info.bus === "number") parts.push("I²C " + info.bus);
      }
      parts.push(info.log_enabled ? t("logEnabledYes") : t("logEnabledNo"));
      dom["sensor-meta"].textContent = parts.join(" · ");
    } else if (state.activeSensor) {
      dom["sensor-meta"].textContent = state.activeSensor;
    } else {
      dom["sensor-meta"].textContent = "";
    }

    const sid = state.activeSensor;
    const lastReading = sid ? state.lastReadings[sid] : null;
    const lastOkMs = lastReading ? parseReadingTs(lastReading) : null;
    dom["last-update-value"].textContent = lastOkMs ? formatHMS(lastOkMs) : t("neverUpdated");
    if (lastReading) {
      dom["last-update-value"].title = formatDateTimeLocal(lastOkMs, true);
    }

    const sensorErr = sid ? state.readErrors[sid] : null;
    const banner = dom["error-banner"];
    if (state.networkError) {
      banner.hidden = false;
      banner.className = "alert alert-error";
      banner.textContent = t("networkErrorBanner", { error: state.networkError });
    } else if (sensorErr) {
      banner.hidden = false;
      banner.className = "alert alert-error";
      banner.textContent = lastReading
        ? t("readErrorBanner", { error: sensorErr })
        : t("readErrorBannerNoData", { error: sensorErr });
    } else {
      banner.hidden = true;
      banner.textContent = "";
    }

    const dot = dom["live-dot"];
    dot.className = "status-dot";
    if (state.networkError || sensorErr) {
      dot.classList.add("is-error");
      dom["live-status-text"].textContent = state.networkError ? t("statusOffline") : t("statusError");
    } else if (state.paused) {
      dot.classList.add("is-paused");
      dom["live-status-text"].textContent = t("statusPaused");
    } else if (!state.started) {
      dot.classList.add("is-loading");
      dom["live-status-text"].textContent = t("statusLoading");
    } else {
      dot.classList.add("is-ok");
      dom["live-status-text"].textContent = t("statusOnline");
    }
  }

  function updateCountdown() {
    const node = dom["next-update-text"];
    if (!node) return;
    if (state.paused) {
      node.textContent = t("autoUpdatePaused");
      return;
    }
    if (state.pollInFlight) {
      node.textContent = t("refreshing");
      return;
    }
    if (state.nextPollAt > 0) {
      const remain = Math.max(0, (state.nextPollAt - Date.now()) / 1000);
      node.textContent = t("nextUpdateIn", { sec: remain.toFixed(1) });
    }
  }

  function renderCurrentCards() {
    const keys = currentMetricKeys();
    const reading = state.lastReadings[state.activeSensor];
    const values = reading && reading.values ? reading.values : null;
    const prev = state.prevValues[state.activeSensor] || null;
    const isStale = Boolean(state.networkError || state.readErrors[state.activeSensor]);

    reconcileOrderedChildren(dom["current-grid"], keys, cardNodes, function (metric) {
      return buildReadingCard(metric);
    });
    dom["current-grid"].dataset.count = String(keys.length);

    keys.forEach(function (key) {
      const refs = cardNodes.get(key);
      const meta = metricMeta(key);
      refs.root.className = "reading-card " + meta.accent + (isStale && values ? " is-stale" : "");
      refs.label.textContent = metricLabel(key);
      const val = values ? values[key] : undefined;
      refs.value.textContent = formatMetricValue(val, meta.decimals);
      refs.unit.textContent = meta.unit;

      if (values && prev && typeof val === "number" && typeof prev[key] === "number" && Number.isFinite(prev[key])) {
        const diff = val - prev[key];
        let cls = "delta-flat";
        let arrow = "→";
        if (Math.abs(diff) >= Math.pow(10, -meta.decimals) * 0.5) {
          if (diff > 0) { cls = "delta-up"; arrow = "↑"; }
          else { cls = "delta-down"; arrow = "↓"; }
        }
        const shownDiff = cls === "delta-flat" ? 0 : diff;
        const sign = shownDiff > 0 ? "+" : "";
        refs.delta.textContent = arrow + " " + sign + shownDiff.toFixed(meta.decimals) + (meta.unit ? " " + meta.unit : "");
        refs.delta.className = "reading-delta " + cls;
        refs.footerLabel.textContent = isStale ? t("lastKnownTag") : t("vsLast");
      } else if (values) {
        refs.delta.textContent = "--";
        refs.delta.className = "reading-delta delta-flat";
        refs.footerLabel.textContent = isStale ? t("lastKnownTag") : t("vsLast");
      } else {
        refs.delta.textContent = t("waitingFirst");
        refs.delta.className = "reading-delta delta-flat";
        refs.footerLabel.textContent = "";
      }
    });
  }

  function buildReadingCard(metric) {
    const meta = metricMeta(metric);
    const card = document.createElement("article");
    card.className = "reading-card " + meta.accent;

    const top = document.createElement("div");
    top.className = "reading-top";
    const iconSpan = document.createElement("span");
    iconSpan.className = "reading-icon";
    iconSpan.setAttribute("aria-hidden", "true");
    iconSpan.innerHTML = ICONS[meta.icon] || ICONS.activity;
    const labelSpan = document.createElement("span");
    labelSpan.className = "reading-label";
    labelSpan.textContent = metricLabel(metric);
    top.appendChild(iconSpan);
    top.appendChild(labelSpan);

    const valRow = document.createElement("div");
    valRow.className = "reading-value-row";
    const valSpan = document.createElement("span");
    valSpan.className = "reading-value";
    valSpan.textContent = "--";
    const unitSpan = document.createElement("span");
    unitSpan.className = "reading-unit";
    unitSpan.textContent = meta.unit;
    valRow.appendChild(valSpan);
    valRow.appendChild(unitSpan);

    const footer = document.createElement("div");
    footer.className = "reading-footer";
    const footerLabel = document.createElement("span");
    footerLabel.className = "reading-footer-label";
    footerLabel.textContent = t("vsLast");
    const deltaSpan = document.createElement("span");
    deltaSpan.className = "reading-delta delta-flat";
    footer.appendChild(footerLabel);
    footer.appendChild(deltaSpan);

    card.appendChild(top);
    card.appendChild(valRow);
    card.appendChild(footer);

    const refs = { root: card, label: labelSpan, value: valSpan, unit: unitSpan, delta: deltaSpan, footerLabel: footerLabel };
    cardNodes.set(metric, refs);
    return refs;
  }

  function reconcileOrderedChildren(container, orderedKeys, map, factory) {
    const keep = new Set(orderedKeys);
    for (const [key, refs] of Array.from(map.entries())) {
      if (!keep.has(key)) {
        refs.root.remove();
        map.delete(key);
      }
    }
    orderedKeys.forEach(function (key, idx) {
      let refs = map.get(key);
      if (!refs) {
        refs = factory(key);
      }
      const childAtIdx = container.children[idx];
      if (childAtIdx !== refs.root) {
        container.insertBefore(refs.root, childAtIdx || null);
      }
    });
  }

  function renderMetricChips(container, kind, hiddenSet) {
    const keys = sectionMetricKeys(kind);
    const focusMetric = document.activeElement && container.contains(document.activeElement)
      ? document.activeElement.getAttribute("data-metric")
      : null;

    container.innerHTML = "";
    keys.forEach(function (key) {
      const meta = metricMeta(key);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "metric-chip";
      btn.dataset.metric = key;
      const enabled = !hiddenSet.has(key);
      btn.setAttribute("aria-pressed", enabled ? "true" : "false");
      const dot = document.createElement("span");
      dot.className = "chip-dot " + meta.dot;
      dot.setAttribute("aria-hidden", "true");
      const text = document.createElement("span");
      text.textContent = metricLabel(key);
      btn.appendChild(dot);
      btn.appendChild(text);
      btn.addEventListener("click", function () {
        if (hiddenSet.has(key)) hiddenSet.delete(key);
        else hiddenSet.add(key);
        if (kind === "live") renderLiveSection();
        else renderHistoryChartsOnly();
      });
      container.appendChild(btn);
    });

    if (focusMetric) {
      const nextFocus = container.querySelector('[data-metric="' + CSS.escape(focusMetric) + '"]');
      if (nextFocus) nextFocus.focus();
    }
  }

  function renderLiveSection() {
    const hidden = state.hiddenLiveMetrics;
    renderMetricChips(dom["live-metric-chips"], "live", hidden);
    const visible = sectionMetricKeys("live").filter(function (k) { return !hidden.has(k); });
    syncCharts("live", dom["live-charts"], visible);

    const now = Date.now();
    const windowMs = state.liveWindowMin * 60000;
    const domainX = [now - windowMs, now];
    const buf = state.liveBuffers[state.activeSensor] || [];

    visible.forEach(function (metric) {
      const chart = chartInstances.live.get(metric);
      const pts = [];
      for (let i = 0; i < buf.length; i++) {
        const v = buf[i].values ? buf[i].values[metric] : undefined;
        if (typeof v === "number" && Number.isFinite(v)) {
          pts.push({ ts: buf[i].ts, value: v });
        }
      }
      chart.setData(pts, domainX);
    });
  }

  function syncCharts(kind, container, visibleMetrics) {
    const map = chartInstances[kind];
    const keep = new Set(visibleMetrics);
    for (const [key, chart] of Array.from(map.entries())) {
      if (!keep.has(key)) {
        if (chart.resizeObserver) chart.resizeObserver.disconnect();
        chart.root.remove();
        map.delete(key);
      }
    }
    visibleMetrics.forEach(function (metric, idx) {
      let chart = map.get(metric);
      if (!chart) {
        chart = new MetricChart(metric);
        map.set(metric, chart);
      }
      // Refresh header labels in case language changed
      chart.renderHeader();
      const childAtIdx = container.children[idx];
      if (childAtIdx !== chart.root) {
        container.insertBefore(chart.root, childAtIdx || null);
      }
    });
    container.dataset.count = String(visibleMetrics.length);
  }

  function currentHistoryBoundsMs() {
    if (state.historyData && Number.isFinite(state.historyData.start) && Number.isFinite(state.historyData.end)) {
      return [state.historyData.start * 1000, state.historyData.end * 1000];
    }
    const now = Date.now();
    return [now - state.historyRangeHours * 3600000, now];
  }

  function renderHistorySection() {
    const data = state.historyData;
    const errBox = dom["history-error"];
    const disabledBox = dom["history-disabled"];
    const emptyBox = dom["history-empty"];
    const metaBox = dom["history-meta"];

    errBox.hidden = true;
    errBox.textContent = "";
    disabledBox.hidden = true;
    emptyBox.hidden = true;
    metaBox.textContent = "";
    metaBox.innerHTML = "";

    if (state.historyError && !data) {
      dom["history-source"].textContent = t("historySourceEnabled");
      errBox.hidden = false;
      errBox.textContent = t("historyLoadError", { error: state.historyError });
      dom["history-charts"].hidden = true;
      dom["history-metric-chips"].hidden = true;
      return;
    }

    if (!data) {
      dom["history-source"].textContent = state.historyLoading ? t("historyLoading") : t("historySourceEnabled");
      dom["history-charts"].hidden = true;
      dom["history-metric-chips"].hidden = true;
      return;
    }

    if (!data.enabled) {
      dom["history-source"].textContent = t("historySourceDisabled");
      disabledBox.hidden = false;
      dom["history-charts"].hidden = true;
      dom["history-metric-chips"].hidden = true;
      return;
    }

    dom["history-source"].textContent = t("historySourceEnabled");
    if (state.historyError) {
      errBox.hidden = false;
      errBox.textContent = t("historyLoadError", { error: state.historyError });
    }

    // Meta info items (plain compact text separated by spacing)
    appendMetaBadge(metaBox, "meta-item", t("historyMetaPoints", { shown: data.returned || 0, total: data.total_matched || 0 }));
    if (typeof data.interval_seconds === "number" && data.interval_seconds > 0) {
      const secText = Number.isInteger(data.interval_seconds)
        ? String(data.interval_seconds)
        : String(Number(data.interval_seconds.toFixed(2)));
      appendMetaBadge(metaBox, "meta-item", t("historyMetaInterval", { sec: secText }));
    }
    appendMetaBadge(
      metaBox,
      "meta-item",
      t("historyMetaRange", {
        start: formatDateTimeLocal(data.start * 1000, false),
        end: formatDateTimeLocal(data.end * 1000, false),
      })
    );
    if (state.historyAutoRefresh) {
      appendMetaBadge(metaBox, "meta-item meta-ok", t("historyMetaAuto"));
    }
    if (data.truncated) {
      appendMetaBadge(metaBox, "meta-warn", t("historyMetaTruncated"));
    } else if ((data.total_matched || 0) > (data.returned || 0)) {
      appendMetaBadge(metaBox, "meta-item", t("historyMetaDownsampled"));
    }

    renderHistoryChartsOnly();
  }

  function appendMetaBadge(container, cls, text) {
    const span = document.createElement("span");
    if (cls) span.className = cls;
    span.textContent = text;
    container.appendChild(span);
  }

  function renderHistoryChartsOnly() {
    const data = state.historyData;
    if (!data || !data.enabled) {
      return;
    }
    const hidden = state.hiddenHistoryMetrics;
    renderMetricChips(dom["history-metric-chips"], "history", hidden);
    dom["history-metric-chips"].hidden = false;

    const visible = sectionMetricKeys("history").filter(function (k) { return !hidden.has(k); });
    const series = (data.series && data.series[state.activeSensor]) || [];
    const domainX = currentHistoryBoundsMs();

    let totalVisiblePoints = 0;
    const pointsByMetric = {};
    visible.forEach(function (metric) {
      const pts = [];
      for (let i = 0; i < series.length; i++) {
        const v = series[i].values ? series[i].values[metric] : undefined;
        if (typeof v === "number" && Number.isFinite(v)) {
          pts.push({ ts: series[i].ts * 1000, value: v });
        }
      }
      pointsByMetric[metric] = pts;
      totalVisiblePoints += pts.length;
    });

    const emptyBox = dom["history-empty"];
    const chartsBox = dom["history-charts"];
    if (series.length === 0 || totalVisiblePoints === 0 || visible.length === 0) {
      emptyBox.hidden = false;
      chartsBox.hidden = true;
    } else {
      emptyBox.hidden = true;
      chartsBox.hidden = false;
      syncCharts("history", chartsBox, visible);
      visible.forEach(function (metric) {
        chartInstances.history.get(metric).setData(pointsByMetric[metric], domainX);
      });
    }
  }

  function renderAll() {
    updateStaticTexts();
    renderControlLabels();
    renderSensorSelect();
    renderSensorMetaAndStatus();
    renderCurrentCards();
    renderLiveSection();
    renderHistorySection();
    updateCountdown();
  }

  /* ------------------------------------------------------------------ *
   * Data fetching: sensors, health, live polling, history
   * ------------------------------------------------------------------ */

  async function fetchJson(url, options) {
    const resp = await fetch(url, Object.assign({ cache: "no-store" }, options || {}));
    let body = null;
    try {
      body = await resp.json();
    } catch (_err) {
      body = null;
    }
    if (!resp.ok) {
      const msg = body && body.error ? body.error : "HTTP " + resp.status;
      const err = new Error(msg);
      err.status = resp.status;
      err.body = body;
      throw err;
    }
    return body;
  }

  async function loadSensorsAndHealth() {
    try {
      const results = await Promise.all([
        fetchJson("/api/v1/sensors"),
        fetchJson("/api/v1/health").catch(function () { return null; }),
      ]);
      const sensorsPayload = results[0];
      const health = results[1];
      state.sensors = (sensorsPayload && Array.isArray(sensorsPayload.sensors)) ? sensorsPayload.sensors : [];
      if (health && health.version) {
        dom["footer-version"].textContent = "Sensor Nexus v" + health.version;
      }

      const ids = state.sensors.map(function (s) { return s.id; });
      if (!ids.length) {
        state.activeSensor = null;
      } else if (!state.activeSensor || !ids.includes(state.activeSensor)) {
        state.activeSensor = ids[0];
      }
      renderSensorSelect();
      renderSensorMetaAndStatus();
      renderCurrentCards();
      renderLiveSection();
    } catch (err) {
      state.networkError = err && err.message ? err.message : String(err);
      renderSensorMetaAndStatus();
    }
  }

  function scheduleNextPoll() {
    if (state.pollTimer) {
      clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
    if (state.paused || document.hidden || !state.activeSensor) {
      state.nextPollAt = 0;
      updateCountdown();
      return;
    }
    const delayMs = state.refreshIntervalSec * 1000;
    state.nextPollAt = Date.now() + delayMs;
    state.pollTimer = setTimeout(function () {
      state.pollTimer = null;
      pollReadings();
    }, delayMs);
    updateCountdown();
  }

  async function pollReadings(force) {
    if (state.pollInFlight || (document.hidden && !force) || (state.paused && !force)) {
      return;
    }
    state.pollInFlight = true;
    if (state.nextPollAt) {
      state.nextPollAt = 0;
    }
    dom["refresh-now-icon"].classList.add("is-spinning");
    updateCountdown();

    const controller = new AbortController();
    state.abortController = controller;
    const timeoutMs = Math.min(30000, Math.max(6000, state.refreshIntervalSec * 2000));
    const timeoutId = setTimeout(function () { controller.abort(); }, timeoutMs);

    try {
      const data = await fetchJson("/api/v1/readings", { signal: controller.signal });
      state.networkError = null;
      state.started = true;

      const readings = Array.isArray(data.readings) ? data.readings : [];
      const seen = new Set();
      readings.forEach(function (r) {
        if (!r || !r.sensor) return;
        seen.add(r.sensor);
        const prev = state.lastReadings[r.sensor];
        if (prev && prev.values) {
          state.prevValues[r.sensor] = prev.values;
        }
        state.lastReadings[r.sensor] = r;
        state.readErrors[r.sensor] = null;
        recordLivePoint(r.sensor, parseReadingTs(r), r.values || {});
      });

      const errors = Array.isArray(data.errors) ? data.errors : [];
      errors.forEach(function (e) {
        if (e && e.sensor) {
          state.readErrors[e.sensor] = e.error || "read error";
        }
      });
      // If active sensor is missing from both lists, mark error defensively
      if (state.activeSensor && !seen.has(state.activeSensor) && !state.readErrors[state.activeSensor]) {
        state.readErrors[state.activeSensor] = "no reading returned";
      }
    } catch (err) {
      if (err && err.body && Array.isArray(err.body.errors)) {
        // HTTP 503 still carries structured per-sensor errors
        err.body.errors.forEach(function (e) {
          if (e && e.sensor) state.readErrors[e.sensor] = e.error || "read error";
        });
        state.networkError = null;
      } else if (err && err.name === "AbortError") {
        state.networkError = state.lang === "zh" ? "请求超时" : "request timed out";
      } else {
        state.networkError = err && err.message ? err.message : String(err);
      }
    } finally {
      clearTimeout(timeoutId);
      state.pollInFlight = false;
      state.abortController = null;
      dom["refresh-now-icon"].classList.remove("is-spinning");
      renderSensorMetaAndStatus();
      renderCurrentCards();
      renderLiveSection();
      scheduleNextPoll();

      if (state.historyAutoRefresh) {
        const minGap = Math.max(5000, state.refreshIntervalSec * 1000);
        if (Date.now() - state.lastHistoryLoadedAt >= minGap) {
          loadHistory();
        }
      }
    }
  }

  let historyRequestSeq = 0;
  let historyAbortController = null;

  async function loadHistory() {
    const seq = ++historyRequestSeq;
    if (historyAbortController) {
      historyAbortController.abort();
    }
    const controller = new AbortController();
    historyAbortController = controller;
    state.historyLoading = true;

    const params = new URLSearchParams();
    params.set("limit", "1200");
    if (state.activeSensor) {
      params.set("sensor", state.activeSensor);
    }
    if (state.historyCustom) {
      params.set("start", String(Math.round(state.historyCustom.startMs / 1000)));
      params.set("end", String(Math.round(state.historyCustom.endMs / 1000)));
    } else {
      params.set("hours", String(state.historyRangeHours));
    }

    try {
      const data = await fetchJson("/api/v1/history?" + params.toString(), { signal: controller.signal });
      if (seq !== historyRequestSeq) return;
      state.historyData = data;
      state.historyError = null;
      state.lastHistoryLoadedAt = Date.now();
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (seq !== historyRequestSeq) return;
      state.historyError = err && err.message ? err.message : String(err);
    } finally {
      if (seq === historyRequestSeq) {
        state.historyLoading = false;
        renderHistorySection();
      }
    }
  }

  /* ------------------------------------------------------------------ *
   * Event bindings & actions
   * ------------------------------------------------------------------ */

  function setTheme(theme) {
    state.theme = theme === "dark" ? "dark" : "light";
    storageSet("theme", state.theme);
    document.documentElement.dataset.theme = state.theme;
    renderThemeButton();
    renderAll();
  }

  function setLang(lang) {
    state.lang = lang === "en" ? "en" : "zh";
    storageSet("lang", state.lang);
    renderAll();
  }

  function applyCustomRangeFromInputs() {
    const startRaw = dom["range-start"].value;
    const endRaw = dom["range-end"].value;
    const errEl = dom["range-error"];
    errEl.hidden = true;

    if (!startRaw || !endRaw) {
      errEl.textContent = t("rangeErrorInvalid");
      errEl.hidden = false;
      return;
    }
    const startMs = new Date(startRaw).getTime();
    const endMs = new Date(endRaw).getTime();
    if (!Number.isFinite(startMs) || !Number.isFinite(endMs)) {
      errEl.textContent = t("rangeErrorInvalid");
      errEl.hidden = false;
      return;
    }
    if (startMs >= endMs) {
      errEl.textContent = t("rangeErrorOrder");
      errEl.hidden = false;
      return;
    }
    if (endMs - startMs > MAX_HISTORY_HOURS * 3600000) {
      errEl.textContent = t("rangeErrorSpan");
      errEl.hidden = false;
      return;
    }

    state.historyCustom = { startMs: startMs, endMs: endMs };
    dom["custom-range-panel"].hidden = true;
    dom["custom-range-btn"].setAttribute("aria-expanded", "false");
    renderControlLabels();
    loadHistory();
  }

  function openCustomPanel(open) {
    const panel = dom["custom-range-panel"];
    panel.hidden = !open;
    dom["custom-range-btn"].setAttribute("aria-expanded", open ? "true" : "false");
    if (open) {
      let startMs;
      let endMs;
      if (state.historyCustom) {
        startMs = state.historyCustom.startMs;
        endMs = state.historyCustom.endMs;
      } else {
        endMs = Date.now();
        startMs = endMs - state.historyRangeHours * 3600000;
      }
      dom["range-start"].value = toDatetimeLocalInputValue(startMs);
      dom["range-end"].value = toDatetimeLocalInputValue(endMs);
      dom["range-error"].hidden = true;
    }
  }

  function bindEvents() {
    document.querySelectorAll("[data-lang]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        setLang(btn.getAttribute("data-lang"));
      });
    });

    dom["theme-toggle"].addEventListener("click", function () {
      setTheme(state.theme === "dark" ? "light" : "dark");
    });

    dom["sensor-select"].addEventListener("change", function () {
      state.activeSensor = dom["sensor-select"].value;
      storageSet("selectedSensor", state.activeSensor);
      renderSensorMetaAndStatus();
      renderCurrentCards();
      renderLiveSection();
      pollReadings();
      loadHistory();
    });

    dom["refresh-select"].addEventListener("change", function () {
      const sec = clampNumber(dom["refresh-select"].value, 5, 1, 3600);
      state.refreshIntervalSec = sec;
      storageSet("refreshInterval", String(sec));
      scheduleNextPoll();
      updateCountdown();
    });

    dom["pause-btn"].addEventListener("click", function () {
      state.paused = !state.paused;
      renderControlLabels();
      renderSensorMetaAndStatus();
      if (state.paused) {
        if (state.pollTimer) {
          clearTimeout(state.pollTimer);
          state.pollTimer = null;
        }
        state.nextPollAt = 0;
        updateCountdown();
      } else {
        pollReadings();
      }
    });

    dom["refresh-now-btn"].addEventListener("click", function () {
      if (state.pollTimer) {
        clearTimeout(state.pollTimer);
        state.pollTimer = null;
      }
      state.nextPollAt = 0;
      pollReadings(true);
    });

    dom["live-window-group"].addEventListener("click", function (ev) {
      const btn = ev.target.closest("[data-window-min]");
      if (!btn) return;
      const min = Number(btn.getAttribute("data-window-min"));
      if (!Number.isFinite(min) || min <= 0) return;
      state.liveWindowMin = min;
      storageSet("liveWindowMin", String(min));
      renderControlLabels();
      renderLiveSection();
    });

    dom["history-range-group"].addEventListener("click", function (ev) {
      const btn = ev.target.closest("[data-range-hours]");
      if (!btn) return;
      const hours = Number(btn.getAttribute("data-range-hours"));
      if (!Number.isFinite(hours) || hours <= 0) return;
      state.historyCustom = null;
      state.historyRangeHours = hours;
      storageSet("historyRangeHours", String(hours));
      dom["custom-range-panel"].hidden = true;
      dom["custom-range-btn"].setAttribute("aria-expanded", "false");
      renderControlLabels();
      loadHistory();
    });

    dom["custom-range-btn"].addEventListener("click", function () {
      openCustomPanel(dom["custom-range-panel"].hidden);
    });
    dom["apply-range-btn"].addEventListener("click", applyCustomRangeFromInputs);
    [dom["range-start"], dom["range-end"]].forEach(function (input) {
      input.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") {
          ev.preventDefault();
          applyCustomRangeFromInputs();
        }
      });
      input.addEventListener("input", function () {
        dom["range-error"].hidden = true;
      });
    });

    dom["history-reload-btn"].addEventListener("click", function () {
      loadHistory();
    });

    dom["history-auto-checkbox"].addEventListener("change", function () {
      state.historyAutoRefresh = dom["history-auto-checkbox"].checked;
      if (state.historyAutoRefresh) {
        loadHistory();
      }
      renderHistorySection();
    });

    document.addEventListener("visibilitychange", function () {
      if (document.hidden) {
        if (state.pollTimer) {
          clearTimeout(state.pollTimer);
          state.pollTimer = null;
        }
        state.nextPollAt = 0;
        updateCountdown();
      } else {
        if (!state.paused) {
          pollReadings();
          if (state.historyAutoRefresh) loadHistory();
        }
      }
    });

    // Safety tick every 200ms: countdown + fallback timer realignment
    setInterval(function () {
      updateCountdown();
      if (
        !state.paused &&
        !document.hidden &&
        !state.pollInFlight &&
        !state.pollTimer &&
        state.activeSensor
      ) {
        scheduleNextPoll();
      }
    }, 200);

    if (window.matchMedia) {
      const darkMq = window.matchMedia("(prefers-color-scheme: dark)");
      const onSystemTheme = function (ev) {
        if (!storageGet("theme")) {
          setTheme(ev.matches ? "dark" : "light");
        }
      };
      if (darkMq.addEventListener) darkMq.addEventListener("change", onSystemTheme);
    }
  }

  async function init() {
    cacheDom();
    renderAll();
    bindEvents();

    await loadSensorsAndHealth();
    // Kick off first live poll and history load in parallel.
    pollReadings();
    loadHistory();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
