# 硬件接线与系统准备

[返回 README](../README.md) · 语言：中文 / [English](en/hardware.md)

相关文档：[配置说明](configuration.md) · [部署与故障排查](deployment.md)

---

## 驱动工作特性

以下详细特性分别对应内置的 BME280 与 DHT11 驱动；硬件接线和系统依赖见后文。

### BME280 驱动（I2C / SPI）

forced 模式按需实时测量、芯片 ID（`0x60`）校验、Bosch 官方浮点补偿公式，采用 2x 温度、16x 气压、1x 湿度过采样与 IIR 滤波系数 16。SPI 支持模式 0 与模式 3（最高 10 MHz），打开设备后先做一次 `CHIP_ID` dummy 读以把芯片从上电默认的 I2C 接口切换到 SPI 接口，再正式校验芯片 ID。发生 I/O、运行时或超时异常时自动关闭总线句柄、重新打开并重试一次，仍失败则抛出 `SensorError`；访问由互斥锁保护，支持多线程 HTTP 请求。

### DHT11 驱动（GPIO）

18 ms 起始低电平触发测量，基于内核边沿时间戳解码（不依赖用户态逐位轮询计时）；自动兼容 `python3-libgpiod` 1.6.x（Bookworm 默认，输出后背靠背释放并重新请求边沿监听）与 2.x（`LineSettings` + `reconfigure_lines` 原地重配，不释放线路）。按约 80 µs 响应高脉冲同步（兼容漏掉响应低电平首下降沿的情况），校验位时序、校验和与温湿度范围，支持小数位非零的新版 DHT11 与负温度编码。每次 `read()` 都发起新测量，强制相邻启动信号间隔至少约 1.1 s，失败自动关闭句柄重开并最多尝试 4 次，仍失败抛出 `SensorError`。

## 接线（3.3V 电平）

BME280 的 I2C 与 SPI 使用芯片上不同的引脚功能，同一颗 BME280 不能同时接两种总线。请确认逻辑电平为 3.3V。

### I2C 接线

| BME280 引脚 | 树莓派物理引脚 | 说明 |
|---|---|---|
| VCC / VIN | Pin 1（3.3V） | 若模块为 5V 耐压且自带稳压器，也可按模块规格书接 Pin 2（5V） |
| GND | Pin 6（GND） | 地 |
| SDA（SDI） | Pin 3（GPIO2 / SDA1） | I2C 数据 |
| SCL（SCK） | Pin 5（GPIO3 / SCL1） | I2C 时钟 |
| SDO | 悬空或接高为 `0x77`，接地为 `0x76` | 在大多数模块上决定 I2C 从机地址，请以转接板丝印为准 |
| CSB | 接 VDDIO / 3.3V（部分模块板上已上拉） | 数据手册要求 I2C 模式下 CSB 接高以选择 I2C 接口 |

### SPI 接线（4 线 SPI，以下以 SPI0 为例）

| BME280 引脚 | 树莓派物理引脚 | 说明 |
|---|---|---|
| VCC / VIN | Pin 1（3.3V） | 3.3V 供电 |
| GND | Pin 6（GND） | 地 |
| SDI / SDA | Pin 19（GPIO10 / SPI0_MOSI） | SPI 主机输出（MOSI）接传感器数据输入 |
| SDO | Pin 21（GPIO9 / SPI0_MISO） | SPI 传感器数据输出接主机输入（MISO）；SPI 下它不再是 I2C 地址选择脚 |
| SCK / SCL | Pin 23（GPIO11 / SPI0_SCLK） | SPI 时钟 |
| CSB | Pin 24（GPIO8 / SPI0_CE0）或 Pin 26（GPIO7 / SPI0_CE1） | 低电平有效片选，必须连接；CE0 对应 `chip_select: 0`，CE1 对应 `chip_select: 1` |

> 注意：很多廉价 BME280 转接板只引出 4 个 I2C 针脚（VCC、GND、SCL、SDA），或在 PCB 上把 CSB 固定接高、未引出 SDO/CSB，这类模块无法使用 SPI。请选择明确支持 SPI、引出了 CSB 与 SDO 的模块，并参考其丝印/原理图确认引脚对应关系。

### DHT11 接线（GPIO 单总线，3.3V）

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

## 开启总线并安装依赖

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

## 非 root 运行权限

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

可用 `ls -l /dev/i2c-* /dev/spidev* /dev/gpiochip*` 核对实际属组与权限。用户需重新登录，或在 systemd 服务中配置补充组并重启服务后，组成员身份才会生效。systemd 相关设置见[部署与故障排查](deployment.md#以非-root-用户运行)。
