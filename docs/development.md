# 开发与扩展

[返回 README](../README.md) · 语言：中文 / [English](en/development.md)

相关文档：[配置说明](configuration.md) · [HTTP API](api.md)

---

## 架构概览

运行在树莓派等 Linux 设备上的轻量级传感器 Web API 服务。服务基于 **Python 标准库 HTTP 服务 + `smbus2`（I2C）/ `spidev`（SPI）/ `python3-libgpiod`（GPIO）**，无需 Web 框架或虚拟环境，要求 Python >= 3.10，可直接使用 Raspberry Pi OS 自带的系统 Python 运行。除访问硬件所需的 `smbus2` / `spidev` / `gpiod` 外，运行时代码仅依赖 Python 标准库（`pyproject.toml` 中 `dependencies = []`），且三者都在首次访问对应硬件时才延迟导入。

当前支持 **Bosch BME280**（温度、气压、相对湿度，`driver: "bme280"`）和 **Aosong DHT11**（温度、相对湿度，`driver: "dht11"`）。BME280 同一驱动支持 **I2C 和 4 线 SPI** 两种接口，通过传感器配置中的 `interface` 字段（`"i2c"` 或 `"spi"`，默认 `"i2c"`）选择；驱动会校验芯片 ID（`0x60`），因此不会接受 BMP280 或其他总线设备。DHT11 通过 **GPIO 单总线**（`interface: "gpio"`，省略 `interface` 时自动采用）连接，直接使用系统 `python3-libgpiod`（兼容 libgpiod 1.6.x 与 2.x Python 绑定），不需要修改设备树 overlay 或重启。代码按驱动插件架构组织，便于后续接入其他传感器。

## 项目目录结构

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
├── docs/                       # 详细文档（中文在 docs/，英文在 docs/en/）
├── tests/                      # 标准库 unittest 测试（含内存模拟 SMBus、SpiDev 与 gpiod v1/v2）
├── config.example.json         # 示例 JSON 配置
└── pyproject.toml              # 包元数据（要求 Python >= 3.10）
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
