# Metalio Simulator

在 Apple Silicon Mac 上用乐鑫 [esp-emu 1.6.0](https://github.com/espressif/esp-emulator/releases/tag/v1.6.0) 运行已有的 `470-reader` 固件。窗口显示固件绘制的 EPDiy 帧缓冲，鼠标通过虚拟 FT6336U 触控芯片操作设备。

<img src="docs/first-frame.png" width="194" alt="开机引导"> <img src="docs/home.png" width="194" alt="设备桌面"> <img src="docs/weread.png" width="194" alt="微信读书登录入口">

## 打开阅读器

双击 [Metalio.command](Metalio.command)，或在本仓库根目录运行 `make live`。使用相邻的 `../weread-firmware/build/470-reader` 构建和它引用的字库。首次使用需要网络下载工具，安装好后可离线启动。请保留启动终端，使用窗口关闭按钮或 ⌘W 正常退出。

在开机引导中保留「简体中文」，点击「下一步」→「暂时跳过」→「开始使用」。在桌面第一排中间点击「微信读书」，即可看到「微信扫码登录」。模拟器限制外网访问，当前验证到登录入口，没有进行扫码、书架同步或 SD 卡挂载。状态栏可能显示 WiFi 扫描中，串口有未接入外设的告警。

| 命令 | 用途 |
| --- | --- |
| `make live` | 打开可操作窗口，正常关闭时保存本机虚拟设置，下次启动可直接进桌面 |
| `make fresh` | 从空白 NVS 手动体验开机引导，独立运行，不覆盖已保存的设置 |
| `make weread` | 自动识别默认中文引导页或桌面，通过窗口点击进入微信读书，保留窗口供手动操作 |
| `make smoke` | 在独立窗口从空白 NVS 开始，依次校验语言、网络、完成页、桌面、登录入口，成功后关闭 |
| `make test` | 离线运行触控、显存传输和图像解码等单元测试 |

- 屏幕支持单点点击、按住和拖动。窗口大小可调，坐标始终映射到 684 × 1216。
- 下方三个按键从左到右对应上页、主页、下页，键盘可用 ←、Home、→。各页面由固件决定具体行为。
- 点击右上角相机或按 ⌘S 保存原始尺寸 PNG。点击运行状态或按空格暂停和恢复。静置两分钟自动暂停，点击屏幕会恢复并发送该次触摸。
- 普通窗口产物在 `out/live/`，独立窗口产物在 `out/fresh/`，包括串口日志 `uart.log` 和模拟镜像 `reader.bin`。普通窗口下次启动时将 `settings.bin` 中的 16 KiB NVS 写入新组装的模拟镜像。虚拟设置可能含用户数据，整个 `out/` 保留在本地。
- 自动导航只在画面与 `docs/` 中的参考页匹配时点击，忽略顶部 64 行状态栏。换主题、改语言或换固件布局后可能停止匹配，此时可手动操作。`make smoke` 会在不匹配时超时报错。

## 实时显示和触控

[screen.py](screen.py) 连接模拟器的 GDB 远程接口。每次固件进入 `Draw` 时读取 `s_hl.front_fb` 的 415,872 字节，解除断点、单步并重新布置断点。窗口只在固件提交绘制时更新。调试暂停会影响时序，界面用于观察目标画面及交互，物理刷新效果和耗时需实机验证。

[runtime.py](runtime.py) 使用乐鑫 [联合仿真接口](https://github.com/espressif/esp-emulator/blob/v1.6.0/docs/guides/HOST-INTERFACES.md) 和固定版本的 [wire.py](https://github.com/espressif/esp-emulator/blob/v1.6.0/tools/cosim_tcp/wire.py)。I²C1 由 GPIO1 和 GPIO0 接入，触控、电源和 IO 扩展在同一条总线上。[touch.py](touch.py) 在地址 `0x38` 应答 ID 和版本查询。按下时拉低 GPIO5，固件从 `0x02` 读取六字节触点报告。按下与释放会分别保留到固件采样，连续移动只保留最近坐标。这里只模拟单指、盖板按键和启动所需寄存器，未模拟固件升级或多点触控。

运行窗口需要带 Tk 的 Python 和 Pillow。已在 ESP-IDF 6.1 的 Python 3.12 和 Tk 9 下验证。首次启动自动下载并校验 Python 通信模块到 `.tools/esp_wire.py`。窗口使用两个临时本机 TCP 端口。它只使用本地构建产物，无需连接真机或提供原机备份。

## 单独验证首帧

在本仓库根目录运行。默认使用相邻的 `../weread-firmware/build/470-reader` 构建目录及其引用的字库。

```sh
make capture
open out/capture/first-frame.png
```

首次运行若缺少模拟器，`make setup` 会自动下载 Apple Silicon 版，校验压缩包 SHA-256 后安装到本仓库的 `.tools/esp-emu`。已有此文件时可以离线运行。脚本使用 `esptool merge-bin` 在本地组装 16 MiB 镜像，核对应用和 ELF 的匹配关系，限制模拟器网络访问，并在固件报告显示就绪时结束。单帧命令每次都从空白 NVS 开始。无需连接设备或提供原机备份。

| 命令 | 成功条件 |
| --- | --- |
| `make baseline` | 无板级外设时进入应用，复现 TCA9555 缺失和屏幕供电检查失败，日志保存至 `out/baseline/uart.log` |
| `make capture` | 命中三个断点，确认第一次刷新前后缓冲内容相同，导出 PNG |
| `make test` | 离线测试灰阶、方向、帧长度、空白帧、帧内容不一致及应用与 ELF 不匹配 |

### 环境

已验证 ESP-IDF v6.1、Python 3.12、esp-gdb 17.1_20260402 和 [requirements.txt](requirements.txt) 中的依赖。默认使用 `~/esp/tools-6.1` 下的工具链和 `python_env/idf6.1_py3.12_env`。其他环境可激活 ESP-IDF 后指定路径。

```sh
make capture BUILD=/path/to/weread-firmware/build/470-reader \
  PYTHON="$(command -v python3)" GDB="$(command -v riscv32-esp-elf-gdb)" \
  ESP_EMU_PATH=/path/to/esp-emu
```

请保留构建目录中的 `board-profile.txt`、`flasher_args.json`、`flash_args`、后者引用的六份文件以及与应用匹配的未剥离 ELF。脚本每次从 ELF 解析断点和状态变量地址。若固件改名、优化掉这些符号或调整 EPDiy 状态结构，需要同步更新 [capture.py](capture.py)。GDB 使用临时本机 TCP 端口，运行环境需要允许本地连接。

## 首次单帧实验记录

使用已有的 Metalio-E-Ink4-Plus 2.0.94 阅读版构建产物。ESP32-S31 rev 0.0 从 ROM 和引导程序启动，在 `0x80000` 加载应用，检测到 16 MiB PSRAM。没有修改固件或重新编译。以下地址只对应本次构建。

| 检查点 | 本次观察 |
| --- | --- |
| `app_main` | 线程 1 命中 `0x400065c4`，串口打印 `Main: Board bring-up` |
| `Draw` | 线程 2 命中 `0x40056e82`，`drawing_sequence=1`，`startup_frame=1`，从 `0x50072180` 读取 front_fb |
| `epd_poweroff` | 首次绘制后的断点命中 `0x4004d750`，`startup_frame=0`，从 `0x5000c8c0` 读取 back_fb |
| 串口 | `LVGL home ready`，随后 `board ready display=ok sd=FAIL` |

[panel.py](panel.py) 使用 [esp-emu 的 I²C 寄存器模型](https://github.com/espressif/esp-emulator/blob/main/docs/guides/CLI.md#i2c-devices)，在 I²C1 上模拟 TCA9555（地址 `0x20`，输入默认高）和 SY7636A（地址 `0x62`，寄存器 `0x07` 为 `0x01`，表示电源就绪）。这是为了走通固件支持的一条上电路径，实际设备的电源芯片型号仍需单独确认。

两份 415,872 字节的缓冲区逐字节相同。每个字节的低四位对应偶数列，高四位对应奇数列。解码时将 16 级灰度映射到 0 至 255，按固件坐标从物理 1216 × 684 转为竖屏 684 × 1216。截图呈现固件提交的像素，无法验证实体面板的残影、波形或电压。单帧命令只模拟供电和 IO 扩展，出现触控和 SD 卡告警符合预期。需要操作触摸屏时请运行 `make live`。

### 产物与校验

`out/capture/` 包含 `uart.log`、`probe.gdb`、`gdb.log`、`reader.bin`、`front.raw`、`back.raw` 和 `first-frame.png`，下次执行同一命令会重新生成。运行失败时先查看该目录的日志。Git 只跟踪代码、文档和示例截图。

| 本次产物 | SHA-256 |
| --- | --- |
| 应用 ELF | `3af1cb2218edee77badd166be870a9a6ac8ee4b66b360e82af9a1fa7ce8b4721` |
| 合并镜像 | `c203e9675b98f002b9b20a38e4898a67fb8c3deb0e3cb07811c4f3dbe4979b43` |
| 首帧原始数据 | `e903db4f10468b58550f9e6d7868777a2b421f8c63921da135a470b3e9bc46a5` |
