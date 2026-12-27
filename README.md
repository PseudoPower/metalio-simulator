# Metalio Simulator

在 Apple Silicon Mac 上用乐鑫 [esp-emu 1.6.0](https://github.com/espressif/esp-emulator/releases/tag/v1.6.0) 启动已有的 `470-reader` 固件，通过 ESP-IDF 的 RISC-V GDB 验证 `app_main()` 和首次屏幕刷新。下图来自这次冷启动的 EPDiy 帧缓冲，默认选中简体中文。

<img src="docs/first-frame.png" alt="Metalio 470 的开机引导，系统语言选择页" width="342">

## 复现首帧

在本仓库根目录运行。默认使用相邻的 `../weread-firmware/build/470-reader` 构建目录及其引用的字库。

```sh
make capture
open out/capture/first-frame.png
```

首次运行若缺少模拟器，`make setup` 会自动下载 Apple Silicon 版，校验压缩包 SHA-256 后安装到本仓库的 `.tools/esp-emu`。已有此文件时可以离线运行。脚本使用 `esptool merge-bin` 在本地组装 16 MiB 镜像，核对应用和 ELF 的匹配关系，限制模拟器网络访问，并在固件报告显示就绪时结束。每次运行都从空白 NVS 开始。无需连接设备或提供原机备份。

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

## 这次实验验证了什么

使用已有的 Metalio-E-Ink4-Plus 2.0.94 阅读版构建产物。ESP32-S31 rev 0.0 从 ROM 和引导程序启动，在 `0x80000` 加载应用，检测到 16 MiB PSRAM。没有修改固件或重新编译。以下地址只对应本次构建。

| 检查点 | 本次观察 |
| --- | --- |
| `app_main` | 线程 1 命中 `0x400065c4`，串口打印 `Main: Board bring-up` |
| `Draw` | 线程 2 命中 `0x40056e82`，`drawing_sequence=1`，`startup_frame=1`，从 `0x50072180` 读取 front_fb |
| `epd_poweroff` | 首次绘制后的断点命中 `0x4004d750`，`startup_frame=0`，从 `0x5000c8c0` 读取 back_fb |
| 串口 | `LVGL home ready`，随后 `board ready display=ok sd=FAIL` |

[panel.py](panel.py) 使用 [esp-emu 的 I²C 寄存器模型](https://github.com/espressif/esp-emulator/blob/main/docs/guides/CLI.md#i2c-devices)，在 I²C1 上模拟 TCA9555（地址 `0x20`，输入默认高）和 SY7636A（地址 `0x62`，寄存器 `0x07` 为 `0x01`，表示电源就绪）。这是为了走通固件支持的一条上电路径，实际设备的电源芯片型号仍需单独确认。

两份 415,872 字节的缓冲区逐字节相同。每个字节的低四位对应偶数列，高四位对应奇数列。解码时将 16 级灰度映射到 0 至 255，按固件坐标从物理 1216 × 684 转为竖屏 684 × 1216。截图呈现固件提交的像素，无法验证实体面板的残影、波形或电压。当前实验没有接入触控和 SD 卡，因此触控初始化失败、无卡告警符合预期。运行到首帧后自动结束，尚无交互窗口。

### 产物与校验

`out/capture/` 包含 `uart.log`、`probe.gdb`、`gdb.log`、`reader.bin`、`front.raw`、`back.raw` 和 `first-frame.png`，下次执行同一命令会重新生成。运行失败时先查看该目录的日志。Git 只跟踪代码、文档和示例截图。

| 本次产物 | SHA-256 |
| --- | --- |
| 应用 ELF | `3af1cb2218edee77badd166be870a9a6ac8ee4b66b360e82af9a1fa7ce8b4721` |
| 合并镜像 | `c203e9675b98f002b9b20a38e4898a67fb8c3deb0e3cb07811c4f3dbe4979b43` |
| 首帧原始数据 | `e903db4f10468b58550f9e6d7868777a2b421f8c63921da135a470b3e9bc46a5` |
