# 硬件接线与系统准备

[返回 README](../README.md) · 语言：中文 / [English](en/hardware.md)

相关文档：[配置说明](configuration.md) · [部署与故障排查](deployment.md)

---

## 驱动工作特性

以下详细特性分别对应内置的 BME280、DHT11 与 DS18B20 驱动；硬件接线和系统依赖见后文。

### BME280 驱动（I2C / SPI）

forced 模式按需实时测量、芯片 ID（`0x60`）校验、Bosch 官方浮点补偿公式，采用 2x 温度、16x 气压、1x 湿度过采样与 IIR 滤波系数 16。SPI 支持模式 0 与模式 3（最高 10 MHz），打开设备后先做一次 `CHIP_ID` dummy 读以把芯片从上电默认的 I2C 接口切换到 SPI 接口，再正式校验芯片 ID。发生 I/O、运行时或超时异常时自动关闭总线句柄、重新打开并重试一次，仍失败则抛出 `SensorError`；访问由互斥锁保护，支持多线程 HTTP 请求。

### DHT11 驱动（GPIO）

18 ms 起始低电平触发测量，基于内核边沿时间戳解码（不依赖用户态逐位轮询计时）；自动兼容 `python3-libgpiod` 1.6.x（Bookworm 默认，输出后背靠背释放并重新请求边沿监听）与 2.x（`LineSettings` + `reconfigure_lines` 原地重配，不释放线路）。按约 80 µs 响应高脉冲同步（兼容漏掉响应低电平首下降沿的情况），校验位时序、校验和与温湿度范围，支持小数位非零的新版 DHT11 与负温度编码。每次 `read()` 都发起新测量，强制相邻启动信号间隔至少约 1.1 s，失败自动关闭句柄重开并最多尝试 4 次，仍失败抛出 `SensorError`。

### DS18B20 驱动（1-Wire，接口 `w1`）

通过 Linux 内核 1-Wire 子系统（`dtoverlay=w1-gpio` + `w1-gpio` + `w1_therm` 内核模块）暴露的 sysfs 文件 `/sys/bus/w1/devices/<rom>/w1_slave` 读取温度，**只使用 Python 标准库**，不依赖 `smbus2`、`spidev` 或 `gpiod`。每次读取 `w1_slave` 时由内核发起一次新的温度转换并等待转换完成（默认 12 位分辨率下最长约 750 ms，属正常现象），因此读取由内核完成精确 1-Wire 时序，不受用户态调度抖动影响。

驱动解析两行 `w1_slave` 内容，同时校验内核报告的 `crc=.. YES` 状态、第 2 行 9 字节暂存器（scratchpad）的 Maxim/Dallas CRC-8，以及 `-55`–`125` °C 的 DS18B20 测温范围；`t=85000`（85.0 °C，芯片上电复位默认值，代表转换未完成或供电中断复位）被视为无效读数。任何解析、CRC、范围或文件读取失败都会按 `0.2` s 间隔重试，最多尝试 3 次，仍失败抛出 `SensorError`。每次读取即用即关文件句柄，访问由互斥锁保护，支持多线程 HTTP 请求。

配置中的 `rom` 用来指定具体哪一颗 DS18B20（sysfs 目录名形如 `28-xxxxxxxxxxxx`，`28` 是 DS18B20 家族码，后 12 位十六进制是出厂唯一序列号；也接受 12 位纯十六进制序列号或以 `28` 开头的 16 位完整 64 位 ROM 码，统一规范化为小写 `28-xxxxxxxxxxxx`）。省略 `rom` 时，只有当 1-Wire 总线上**恰好只有一颗** `28-*` 设备时才会自动选用它；若有多颗则报错并列出全部可用 ROM，提示显式填写 `rom`。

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

### DS18B20 接线（1-Wire，3.3V）

以常见的 TO-92 直插封装 DS18B20 接在默认 1-Wire 引脚 BCM GPIO4（物理 Pin 7）上为例。TO-92 封装引脚编号方法：**芯片印字面朝向自己、引脚朝下**，从左到右依次是 1 脚 GND、2 脚 DQ（数据）、3 脚 VDD。

| DS18B20 引脚 | 树莓派物理引脚 | 说明 |
|---|---|---|
| VDD（芯片 3 脚，电源正） | Pin 1（3.3V） | 推荐普通三线供电（3.3V），不要接到 5V |
| DQ / DATA（芯片 2 脚，数据） | Pin 7（BCM GPIO4，默认 1-Wire 引脚） | 同时通过 **4.7kΩ 上拉电阻接到 3.3V**；若 overlay 指定了 `gpiopin=N`，则接对应的 BCM GPIO |
| GND（芯片 1 脚，电源地） | Pin 6（GND） | 地 |

防水探头（三根或四根线引出）常见颜色为红线 VDD、黑线 GND、黄线（部分厂家为白线或蓝线）DATA，不同厂家配色可能不同，请以供应商规格书或万用表测量为准，不要仅凭颜色盲接。

接线与使用要点：

- **必须启用 `dtoverlay=w1-gpio`（与 DHT11 正好相反）**：DS18B20 由内核 `w1-gpio` 驱动负责 1-Wire 时序，引脚由设备树 overlay 决定（默认 BCM GPIO4，可用 `dtoverlay=w1-gpio,gpiopin=23` 等改成其他 BCM 引脚），所以 JSON 配置里**不写** `pin`、`gpio_chip` 或 `bus`，只用 `rom` 选择器件。注意区分：DHT11 **禁止**加载 `dtoverlay=dht11`，而 DS18B20 **必须**加载 `dtoverlay=w1-gpio`。
- **4.7kΩ 上拉到 3.3V**：1-Wire 是开漏总线，DQ 必须通过 4.7kΩ 电阻上拉到 **3.3V**。树莓派 GPIO 内部上拉约几十 kΩ，对 1-Wire 太弱，不要省略外部 4.7kΩ 电阻。严禁把 DQ 上拉到 5V 接入树莓派 GPIO（不耐 5V），因此 VDD 也建议接 3.3V。
- **同一 1-Wire 总线可并联多颗 DS18B20**：所有 DS18B20 的 VDD 并联接 3.3V、GND 并联接 GND、DQ 并联接同一个 1-Wire GPIO；整条总线**只保留一个** 4.7kΩ 上拉电阻到 3.3V（不要每颗各加一个，否则并联后上拉过强）。每颗芯片有唯一 ROM，用 `ls /sys/bus/w1/devices/` 查看各 `28-*` 目录名后，在配置中为每个实例写不同的 `rom`。
- **推荐普通供电而非寄生供电**：寄生供电（把 VDD 与 GND 短接）在温度转换大电流期间容易掉电复位，导致读出 `85.0` °C 或 CRC 错误，本驱动会将其判为读取失败并重试。请直接接 3.3V VDD 供电。
- **不要与 DHT11 或其他外设共用同一 GPIO**：如果同时接了 DHT11 和 DS18B20，不要让两者接同一个 BCM 引脚（DHT11 的 GPIO 用户态时序与内核 1-Wire 总线会互相干扰）。例如让 DS18B20 用 `dtoverlay=w1-gpio` 默认的 GPIO4（Pin 7），DHT11 接 BCM GPIO17（Pin 11）等其他空闲引脚；同时避开 I2C（GPIO2/3）、SPI（GPIO8–11）和 UART 已占用的引脚。
- **读取延迟**：内核每次读 `w1_slave` 都会触发一次真实转换并等待完成，12 位默认分辨率下单次读取最长约 0.75 s（9/10/11 位分辨率分别约 94/188/375 ms）。因此 DS18B20 的 HTTP 读数请求耗时约零点几秒是正常的；同一条总线上挂很多颗 DS18B20 时，`/api/v1/readings` 会依次读取，总耗时会随颗数累加，Web 仪表盘刷新间隔建议设为 2–10 s 或更长（默认 5 s 通常合适）。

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

DS18B20 使用内核 1-Wire 总线驱动，**必须**在启动配置中启用 `w1-gpio` 设备树 overlay 并重启，不需要安装任何 Python 硬件库：

1. 用 `sudoedit` 编辑 `/boot/firmware/config.txt`（Raspberry Pi OS Bookworm/Trixie；较老的 Bullseye 为 `/boot/config.txt`），在文件末尾（或 `[all]` 段落下）加入：

   ```ini
   dtoverlay=w1-gpio
   # 若默认 GPIO4 被占用，可指定其他 BCM 引脚（例如 GPIO23）：
   # dtoverlay=w1-gpio,gpiopin=23
   ```

   部分系统也可通过 `sudo raspi-config` 的 Interface Options（接口选项）中的 1-Wire 项开启；无论用哪种方式，最终效果都是写入 `dtoverlay=w1-gpio`。
2. 保存后执行 `sudo reboot` 重启（设备树 overlay 只有在启动加载阶段生效，仅 `modprobe` 不能让未声明 overlay 的引脚映射生效）。
3. 重启后确认内核模块与 sysfs 设备目录出现：

   ```bash
   lsmod | grep -E 'w1|wire'            # 应能看到 w1_gpio、w1_therm、wire
   ls -l /sys/bus/w1/devices/           # 应出现 w1_bus_master1 和 28-xxxxxxxxxxxx 目录
   cat /sys/bus/w1/devices/28-*/w1_slave
   ```

   `w1_bus_master1` 是 1-Wire 总线控制器目录，每颗在线且被枚举到的 DS18B20 对应一个 `28-` 开头的子目录（例如 `28-000000123456`，仅作格式示例）。把该目录名填入传感器的 `rom` 即可固定绑定到某一颗物理传感器。如果 `/sys/bus/w1/devices/` 不存在，先检查 `/boot/firmware/config.txt` 是否已生效并重启；若有 `28-*` 目录但偶发 CRC 报错，重点检查 4.7kΩ 上拉、供电和接线长度。

运行时代码只使用标准库，`smbus2`（I2C）、`spidev`（SPI）与 `gpiod`（GPIO）分别在首次打开对应传感器硬件时延迟导入，DS18B20 直接读取 sysfs 不需要第三方包。在 Raspberry Pi OS 上按上文用 apt 安装即可；在使用 pip 的环境中，也可通过可选依赖安装：BME280 用 `pip install '.[bme280]'`（`smbus2>=0.4`）与 `pip install '.[bme280-spi]'`（`spidev>=3.5`），DHT11 用 `pip install '.[dht11]'`（`gpiod>=1.6`），DS18B20 对应的可选依赖组为 `ds18b20`（空列表，无额外依赖，也可直接运行无需安装）。注意 pip 安装 `gpiod` 会从源码编译扩展，需要系统已安装 `libgpiod-dev` 与 Python 头文件，因此在树莓派上优先推荐 apt 的 `python3-libgpiod`。

## 非 root 运行权限

默认 systemd 单元以 `root` 运行。若要以非特权用户运行，需要把该用户加入对应设备节点所属的组：

- I2C：`/dev/i2c-*` 通常归属 `root:i2c`（`0660`），用户需在 `i2c` 组。
- SPI：`/dev/spidev*` 通常归属 `root:spi`（`0660`），用户需在 `spi` 组（注意它与 I2C 的 `i2c` 是不同的组）。
- GPIO（DHT11）：`/dev/gpiochip*` 通常归属 `root:gpio`（`0660`），用户需在 `gpio` 组。
- 1-Wire（DS18B20）：读取的是 sysfs 文件 `/sys/bus/w1/devices/28-*/w1_slave`，默认权限为 `0444`（所有用户可读），**不需要**把用户加入任何额外组，也不需要配置 `SupplementaryGroups`（只要配置了 `logging.file` 时该用户有日志文件写权限即可）。

```bash
sudo usermod -aG i2c <user>       # 仅 I2C
sudo usermod -aG spi <user>       # 仅 SPI
sudo usermod -aG gpio <user>      # 仅 GPIO（DHT11）
# 或同时使用多种接口（按需组合，DS18B20 无需附加组）：
sudo usermod -aG i2c,spi,gpio <user>
```

可用 `ls -l /dev/i2c-* /dev/spidev* /dev/gpiochip*` 核对实际属组与权限。用户需重新登录，或在 systemd 服务中配置补充组并重启服务后，组成员身份才会生效。systemd 相关设置见[部署与故障排查](deployment.md#以非-root-用户运行)。
