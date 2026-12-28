# KY Studio

Windows 芯片调试助手，支持 I²C 寄存器读写、串口收发和 JTAG 通路检测。

**[下载 Windows x64 单文件 EXE](https://github.com/shadow426/ky_software_tool/releases/latest/download/KYStudio-Windows-x64.exe)** · [版本说明和 SHA-256 校验文件](https://github.com/shadow426/ky_software_tool/releases/latest)

适用于 Windows 10 / 11 x64。下载后双击运行，无需安装 Python、Qt 或 OpenOCD。首次启动需要几秒解包。未连接硬件也可以使用模拟设备和串口回环。连接实物时，请先确认 Windows 已识别对应的 [USB 驱动](#usb-驱动)。

## 测试情况

**I²C 和串口助手已测试。** 下表区分实机验证与模拟测试，方便判断自己的硬件组合是否已覆盖。

| 功能 | 已验证范围 |
| --- | --- |
| I²C 寄存器 | CH341A 实机扫描、连接、连续读取 0xB0 / FF09 和断开。模拟设备验证多字节读写、历史指令和定时任务，另有写入命令组包测试 |
| 串口助手 | 实机 COM 口刷新、打开、收发，参数为 115200、8N1、UTF-8。本地回环验证文本、HEX 和定时发送 |
| JTAG | 已检查 OpenOCD 驱动加载及扫描日志解析。目标板 IDCODE 仍需接板验证 |

CH347、FT4232H 的 I²C 后端尚未完成全套实机验证。当前版本不含固件升级。

## I²C 寄存器

![模拟设备读写寄存器、历史指令和通信记录](docs/i2c.png)

1. 初次体验可保留「模拟设备」。连接实机时点「扫描设备」，选择 USB 适配器，再点「连接」。扫描只枚举 USB 接口。
2. 输入 **8 位偶数写地址**。例如器件手册中 7 位地址为 0x58，填写 0xB0，程序读取时自动发送 0xB1。
3. 寄存器地址为 16 位 HEX，可选择高字节或低字节在前。截图中模拟读写 FF09，高字节在前，写入 A4 后读取 1 字节。实际硬件请按器件手册选择允许操作的寄存器。
4. 点击「收藏到列表」可以预存指令。最近 10 条记录按适配器、通道及编号分别保存。点参数回填，点行内读写按钮直接执行。

**写入立即生效，无确认弹窗。** 更换目标板后请重新核对地址和数据。定时任务立即执行第一笔，上一笔结束后才开始计时。报错、切换页面或退出会停止定时读写。时间戳、适配器、地址与寄存器可分别隐藏，保存时导出当前显示内容。

- CH341A 请选 I²C/SPI 模式，使用 SDA、SCL 并共地。先核对上拉和目标板 I/O 电平，建议从 100 kHz 开始。
- 支持 100 / 400 kHz、1–256 字节。CH341A 写入超过 10 字节或读取超过 28 字节时使用厂商流接口，无法逐字节确认 ACK。
- FT4232H 支持 A、B 通道，DBUS0 接 SCL，DBUS1 输出和 DBUS2 输入用于 SDA。需要合适的开漏转换电路及上拉，不支持时钟拉伸。请勿让推挽高电平与从机低电平直接相连。

## 串口助手

![本地回环下的中英文文本和 HEX 收发](docs/uart.png)

插入串口后点「刷新」，选择 COM 口和通信参数，再点「打开串口」。无硬件时选择「本地回环 · 模拟」，勾选 HEX 发送和接收，发送 AA 55，确认 RX 与 TX 一致。

- 可设置自定义波特率、数据位、校验和停止位。
- 支持 UTF-8、GBK、ASCII、独立 HEX 收发、追加 CRLF 和定时发送。
- 支持时间戳、显示发送、收发计数、清空及保存日志。切换至 I²C 页面后仍可接收串口数据。

## JTAG 通路检测

支持 CH347 原生 DLL 和 OpenOCD，以及 FT4232H A/B 通道的标准四线 JTAG。先关闭占用同一通道的连接。扫描会复位 TAP，只读 IDCODE，不执行擦除或烧录。读取 IDCODE 不能证明整条烧录链路可用。

## USB 驱动

| 接口 | 厂商下载 |
| --- | --- |
| CH340 / CH341 串口 | [CH341SER](https://www.wch.cn/downloads/CH341SER_EXE.html) |
| CH347 串口 | [CH343SER](https://www.wch.cn/downloads/CH343SER_EXE.html) |
| CH341 / CH347 I²C、CH347 原生 JTAG | [CH341PAR](https://www.wch.cn/downloads/CH341PAR_ZIP.html) |
| FT4232H | [D2XX](https://ftdichip.com/drivers/d2xx-drivers/) 用于 I²C，[VCP](https://ftdichip.com/drivers/vcp-drivers/) 用于串口 |

OpenOCD 使用 libusb，可能需要为指定接口单独配置 WinUSB。请勿替换整个复合设备驱动。单文件版包含 [xPack OpenOCD 0.12.0-7](https://github.com/xpack-dev-tools/openocd-xpack/releases/tag/v0.12.0-7) 及其发行说明，参见 [OpenOCD 源码](https://github.com/xpack-dev-tools/openocd) 和 [Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html)。

## 从源码运行与打包

使用 Windows PowerShell 和 Python 3.14 x64。在项目根目录运行以下命令。首次执行 fetch.ps1 将下载并校验固定版本的 OpenOCD。

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt pyinstaller==6.22.3
.\fetch.ps1
.venv\Scripts\python -m unittest -v
.venv\Scripts\python main.py
.\build.ps1
```

生成文件位于 `dist/KYStudio-Windows-x64.exe`。使用 `--self-test` 可生成 `%TEMP%\KYStudio-check.txt`。未安装可选硬件驱动时，对应项目可能显示 FAIL。
