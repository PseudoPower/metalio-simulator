# Metalio Simulator

在 Apple Silicon Mac 上用乐鑫 [esp-emu 1.6.0](https://github.com/espressif/esp-emulator/releases/tag/v1.6.0) 运行已有的 `470-reader` 固件。窗口显示固件绘制的 EPDiy 帧缓冲，鼠标通过虚拟 FT6336U 触控芯片操作设备。

<img src="docs/first-frame.png" width="194" alt="开机引导"> <img src="docs/home.png" width="194" alt="设备桌面"> <img src="docs/weread.png" width="194" alt="微信读书登录入口">

## 打开阅读器

双击 [Metalio.command](Metalio.command) 或运行 `make live` 打开联网桌面。双击 [WeRead.command](WeRead.command) 或在仓库根目录运行 `make login` 即可直接使用微信读书。窗口和终端需要保持打开。关闭窗口或按 ⌘W 正常退出，等终端返回后再切换联网模式。

1. 第一次启动会创建一张虚拟 SD 卡。固件自动导入卡中的测试热点，无需输入家里的 Wi-Fi 密码。`make login` 会自动通过默认中文引导，进入微信读书。如果手动操作，在网络页点「暂时跳过」或连接后的「下一步」，再点「开始使用」。
2. 用手机微信扫描窗口里的二维码，核对登录请求并在手机上确认。过期后点「微信扫码登录」重试。已有有效会话时直接打开书架。
3. 等待「已同步 · 已缓存」。封面随后按页加载。点一本书打开目录，等目录也显示已缓存。首次登录后如果封面仍显示序号，在联网状态下点「刷新」或重新进入书架。
4. 正常关闭，运行 `make cache` 查看写入情况。再双击 [Offline.command](Offline.command) 或运行 `make offline`，等固件尝试联网后显示「离线 · 本地缓存」。打开刚才那本书，确认目录能恢复。关闭后用 `make weread` 恢复联网。

### 正文与续读

使用带正文支持的 `470-reader` 固件构建。旧版只能进入目录，需在相邻固件仓库激活 ESP-IDF 6.1 后执行 `python tools/firmware/build_board.py 470-reader`。模拟器启动时自动装入对应的 BIN 和 ELF。已有虚拟卡和账号可直接复用。

- 选书后点目录行进入沉浸全屏正文。点屏幕左侧翻上一页、右侧翻下一页、中央（或按 BOOT）唤出排版与字体设置菜单，键盘可用 ← 和 → 翻页，按 Home 返回目录。页脚显示当前章名、页码、缓存来源与本页注释入口。跨过章末会自动读取下一章，在章首向前翻会回到上一章末页。
- 排版菜单支持切换内置 `25px`/`30px` 字体或 SD 卡外置 `.ttf`/`.otf`/`.ef` 字体（TTF 支持 `A-`/`A+` 动态调字号），并可调整行距、段距、边距、首行缩进、两端对齐、插图显示与文字抗锯齿。翻页会在本机 SD 卡保存本书的章节和页首位置；下次打开点「续读」或带「续」的目录行即可恢复，待机唤醒后也保持当前位置。
- 正文优先从本地整书 `.epub` 或单章 `.wrc`（含章节 XHTML、插图与脚注）读取，并兼容旧版 `.wrt` 纯文本缓存；支持渲染标题、居中灰度插图和可点击的脚注弹窗。在联网目录页点「离线」或「EPUB」可打开缓存与下载面板，支持批量缓存后 20 章或全书、打包生成完整 `.epub`、直接调用本机原生阅读器打开，以及导出到本机书库目录。
- 当前支持账号可读的 EPUB 和 TXT 书籍（每章正文上限 512 KiB，跳过未购买的付费章节），暂未接入 PDF 与云端阅读进度回写。书籍版本改变后，旧版本的正文和位置不会套用到新版。

### 安装外置中文字体（消除生僻字方块）

内置 Flash 字库因 5 MiB 分区容量限制，只覆盖约五千常用汉字。如阅读时遇到生僻字或繁体字显示为方块，可将任意完整字符集的 `.ttf` / `.otf` 字体安装到虚拟 SD 卡的 `metalio/e-ink/fonts_ttf/` 目录：

```sh
make font FONT=/path/to/font.ttf
make cache
```

请先关闭正在运行的模拟器窗口再执行 `make font`。安装完成后重新打开 `make weread`，进入任意正文轻点屏幕中央 →「字体」即可切换该矢量字体并调节字号（如需在书架/目录界面也使用该字体，可在设备「设置 → 系统字体」中选择）。

下图来自独立测试卡，书名、目录和短文均为测试样例。

<img src="docs/offline-shelf.png" width="194" alt="样例离线书架"> <img src="docs/offline-catalog.png" width="194" alt="样例离线目录"> <img src="docs/reading.png" width="194" alt="样例章节在墨水屏上的第一页">

| 命令 | 用途 |
| --- | --- |
| `make live` | 打开联网阅读器，手动操作 |
| `make login` | 自动进入微信读书，仅在匹配登录入口时请求二维码 |
| `make weread` | 自动打开联网的微信读书，保留窗口，不主动请求二维码 |
| `make offline` | 使用原有 NVS 和 SD 卡断网冷启动，自动打开微信读书 |
| `make cache` | 只读检查书架、目录、正文（`.wrt`/`.wrc`）、整书 `.epub`、进度与外置字体，汇总数量和损坏数 |
| `make font FONT=...` | 将 `.ttf`/`.otf` 字体写入虚拟 SD 卡 `metalio/e-ink/fonts_ttf/`（执行前需关闭模拟器） |
| `make fresh` | 独立的无卡空白设备，限制联网，不保存用户设置 |
| `make smoke` | 无卡回归，依次校验语言、网络、完成页、桌面、登录入口 |
| `make offline-smoke` | 临时 NVS 和样例卡，限制联网，用真实固件逐像素比对离线书架和目录，不使用个人会话 |
| `make reading-smoke` | 在临时卡上测两次冷启动，验证触控、跨章、按键翻页和恢复同一页，不使用真实账号 |
| `make test` | 运行单元测试，无需启动模拟器 |

### 网络、存储和隐私

- 首次运行使用相邻的 `../weread-firmware/build/470-reader` 及其引用的字库，下载并校验模拟器和通信工具。首次制卡还需 ESP-IDF 6.1 及其 Python 环境，默认 `IDF_PATH=~/esp/v6.1`。其他位置可用 `make login IDF_PATH=/path/to/esp-idf PYTHON=/path/to/python`。已安装工具并创建卡后可断网启动。
- [media.py](media.py) 用 ESP-IDF 的 `fatfsgen.py` 初始化 24 MiB FAT16 镜像并写入 `metalio/e-ink/settings/wificonfig.json`。Mac 首次制卡时会用 `fsck_msdos` 规范新卷的父目录标记。已存在的卡直接复用，不自动修复或重新格式化。
- 联网模式使用 esp-emu 的用户态网络和模拟 WPA2 热点 `Metalio-Sim`，固件可访问网络。固件自行校时并验证 HTTPS 证书，Mac 提供启动时的 PCF8563 时钟。地址解析优先使用 Mac 配置中的 IPv4 DNS。如果日志有 IPv6 DNS 转发错误，可以用 `METALIO_DNS` 指定可用的 IPv4 解析器地址。断网模式同时更换模拟热点名和启用 `restrict=yes`，让固件的 Wi-Fi 保持未连接。单独的 `restrict=yes` 仍允许 DNS。
- 普通窗口共用 `out/live/`，包括 `sdcard.img`、模拟 Flash `reader.bin`、退出时写出的 16 KiB NVS `settings.bin`、串口日志和手动截图。它们可能包含登录凭据、书架、正文和本地进度，**未加密，请勿分享或提交**。本目录已排除在 Git 之外。固件的「退出登录」保留卡上缓存。独立引导使用 `out/fresh/`。
- [cache.py](cache.py) 只读检查本项目生成的镜像，按账号目录汇总，不输出账号、书名、章节名或令牌。它核对 JSONL 头、行数和逐行 CRC32，检查 `.wrt` 正文与 `.wrp` 进度记录的长度、格式和 CRC32，校验 `.wrc` 章节容器与整书 `.epub` 的 ZIP 完整性及必需成员，并统计 `metalio/e-ink/fonts_ttf/` 下的外置字体文件，按固件顺序尝试原文件和 `.bak`。封面统计为非空 `.img` 文件数。写入中可能看到中间状态，建议在关闭窗口后检查。

### 窗口操作

- 屏幕支持单点点击、按住和拖动。窗口大小可调，坐标始终映射到 684 × 1216。
- 下方三个按键从左到右对应上页、主页、下页，键盘可用 ←、Home、→。各页面由固件决定具体行为。
- 点击右上角相机或按 ⌘S 保存原始尺寸 PNG，请避开扫码和私人内容。点击运行状态或按空格暂停和恢复。普通窗口静置六分钟自动暂停，独立引导为两分钟。点击屏幕会恢复并发送该次触摸。
- 自动导航用 `docs/` 的参考画面匹配中文引导和登录入口，忽略顶部状态栏。联网桌面只比对应用图标区以避开时间和日期。换主题、改语言或换固件布局后可能停止匹配，此时可手动操作。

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
