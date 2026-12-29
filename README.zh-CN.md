# Intel Edge AI Demo Studio 数字人

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md)

提供酒店、医院和火车站的本地数字人前台，每个场景都有独立的系统提示词、知识库原文和启动配置。

**当前进度**　已根据现有 Ubuntu 组装源码部署候选包，包含六份启动脚本、六份系统提示词和 186 份知识库原文。发布前需在新 ACS-PTH 上完成安装和断开 WAN 后的启动验证。

## 部署环境

| 项目 | 基准配置 |
| --- | --- |
| 机型 | Avalue ACS-PTH |
| 处理器 | Intel Core Ultra X7 358H |
| 内存 | 最低 32 GB。需求规格为 DDR5，具体类型以实机物料清单为准。 |
| 存储 | 至少 256 GB SSD，预留模型下载、转换、前端构建和知识库索引空间。 |
| 操作系统 | Ubuntu Desktop 24.04.4 LTS，amd64 |
| 内核和显卡内核驱动 | `6.17.0-29-generic`，`xe` |
| Intel NPU | `1.33.0.20260529-26625960453~ubuntu24.04` |
| Intel GPU 和 Level Zero | Intel OpenCL/GPU 运行时 `26.27.39122.14-1~24.04~ppa1`，Level Zero 加载器 `1.27.0-1~24.04~ppa2`。详见 [packages.lock](packages.lock)。 |
| OpenVINO | 引擎、辅助服务、口型同步和 Piper 使用 `2026.2.1`。STT、Kokoro 和 OVMS、Whisper 模型导出环境使用 `2026.2.0`，导出环境使用 OpenVINO Tokenizers `2026.2.0.0`。 |
| OpenVINO Model Server | `2026.2.0.5e9dcfc46` |
| Chrome 和 Node.js | Chrome Stable `153.0.8010.52-1`，Node.js `22.18.0` |

## 0. 在 Ubuntu 获取源码

在目标 Ubuntu 电脑上，直接克隆公开仓库 `main` 分支的当前源码。

```bash
sudo apt-get update
sudo apt-get install -y git
git clone --branch main https://github.com/Avalue-Technology/digital-avatar-pth.git "$HOME/digital-avatar-pth"
cd "$HOME/digital-avatar-pth"
ls scripts/install-system.sh
```

后续安装命令都在克隆目录中执行。如果需要固定版本，打开 [Digital Avatar Releases](https://github.com/Avalue-Technology/digital-avatar-pth/releases/tag/v0.1.0-rc.1)，从 **Assets** 下载 `digital-avatar-acs-pth-source.tar.gz`，放到 Ubuntu 用户主目录，再执行以下命令。

```bash
tar -xzf "$HOME/digital-avatar-acs-pth-source.tar.gz" -C "$HOME"
cd "$HOME/digital-avatar-acs-pth"
```

后续安装命令都在解压后的目录中执行。

## 1. 联网并安装系统依赖

用网线将电脑接到已启用 DHCP 的路由器 LAN 口，首次安装时路由器 WAN 口必须接入互联网。保持联网，直到应用构建、模型下载和转换、知识库向量化、数字人形象创建和联机验收全部完成。

Ubuntu 软件包从官方仓库或对应的 [Ubuntu 软件包快照](https://ubuntu.com/server/docs/how-to/software/snapshot-service/) 获取。GPU 和 Level Zero 驱动使用批准的 Intel 软件源，NPU 驱动参考 [Intel 官方发布](https://github.com/intel/linux-npu-driver/releases/tag/v1.33.0)。固定版本的 Chrome 从已配置的 Chrome 仓库或可信原始安装包档案获取。

添加 Intel GPU PPA、刷新软件包索引，并下载固定版本的 NPU 和 Chrome 软件包。请在仓库目录或解压后的目录运行以下命令。 [Intel GPU 安装说明](https://dgpu-docs.intel.com/installation-guides/installing-packages-from-the-intel-ppa.html)

```bash
sudo apt-get update &&
sudo apt-get install -y ca-certificates curl software-properties-common &&
sudo add-apt-repository -y ppa:kobuk-team/intel-graphics &&
sudo apt-get update &&
bash scripts/get-npu-debs.sh &&
bash scripts/get-chrome-deb.sh
```

### ACS-PTH 全新安装建议

如果打算保留 Ubuntu 24.04 当前运行的内核，直接使用下面两个选项。`uname -r` 会显示当前内核版本。APT 会从已配置的软件源选择可用的 Ubuntu 和 Intel GPU 软件包版本。

```bash
uname -r
bash scripts/install-system.sh --check --keep-running-kernel --use-apt-candidates
```

看到 `APT simulation passed` 后再执行安装。`--check` 和 `--apply` 必须使用相同的选项。

```bash
bash scripts/install-system.sh --apply --keep-running-kernel --use-apt-candidates
```

### 何时调整选项

| 安装目标 | `--check` 和 `--apply` 后面的选项 |
| --- | --- |
| 保留当前内核，使用 APT 可用版本 | `--keep-running-kernel --use-apt-candidates` |
| 保留当前内核，使用固定软件包版本 | `--keep-running-kernel` |
| 安装指定的 `6.17.0-29-generic` 内核，使用 APT 可用版本 | `--use-apt-candidates` |
| 按 `packages.lock` 复现完整的固定版本，包括 `6.17.0-29-generic` | 无需额外选项 |

`--keep-running-kernel` 会跳过五个指定的内核包。`--use-apt-candidates` 仍要求 Chrome 和 Intel NPU 软件包使用固定版本。省略 `--keep-running-kernel` 时，内核包也仍须使用指定版本。

若检查对 Ubuntu 或 Intel GPU 软件包报出 `Exact versions unavailable`，且可以接受当前软件源中的版本，请在两条命令中加入 `--use-apt-candidates`。必须保留固定版本的包，请将核实过的 `.deb` 放入 `debs/`，或将其他目录作为两条命令的最后一个参数。若出现 `Packages without an APT candidate` 或依赖错误，请检查 Ubuntu 和 Intel GPU 软件源，重新运行 `--check` 后再安装。

安装完成后重启到预定内核，以桌面用户登录。确认运行中的内核、设备访问权限和用户组，再安装应用。请保留 `--apply` 输出的软件包版本，并在目标电脑上验证这组内核与软件包版本下的 GPU 和 NPU 运行情况。

```bash
uname -r
id -nG
ls -l /dev/dri/renderD* /dev/accel/accel*
google-chrome --version
```

### 在 Ubuntu 上安装 Google Chrome

Ubuntu Desktop 默认不包含 Google Chrome。系统安装脚本通过 APT 安装指定版本的 amd64 Chrome。如果软件源和本地目录没有该版本，脚本会尝试从 Google 下载。也可以在运行系统安装脚本前单独安装 Chrome：

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl
bash scripts/get-chrome-deb.sh
sudo apt-get install ./debs/google-chrome-stable_153.0.8010.52-1_amd64.deb
google-chrome --version
```

场景启动脚本和 GNOME 自动启动会在 AI 服务就绪后直接打开 Google Chrome。桌面默认浏览器设置可以保留。如果找不到 Chrome，启动脚本会显示演示网址，供手动打开。

如果 Google 已停止提供该版本，请从可信档案取得原版安装包。通用的 `current` 下载链接会随发行版本更新。 [Google Chrome installation guide](https://support.google.com/chrome/answer/95346?hl=en).

## 2. 构建应用并下载模型

用桌面用户在已组装的仓库中运行下列命令。应用使用自带的 Node.js 和 Worker 安装流程。参见 [Demo Studio 官方说明](https://github.com/open-edge-platform/edge-developer-kit-reference-scripts/blob/main/samples/ai/edge-ai-demo-studio/README.md)。

```bash
bash scripts/install-app.sh
```

应用安装会下载固定版本的 Qwen3.5 4B INT4 并校验所有模型文件。已安装应用的电脑可运行 `bash scripts/install-qwen35-model.sh` 校验并复用本地模型。参见[模型来源和校验值](MODELS.md)。

应用安装会将经过测试的 Intel XPU-SMI 1.3.6 解包到 `app/thirdparty`。Demo Studio 启动服务时会优先使用该版本。已安装应用的电脑更新仓库后，运行一次 `bash scripts/install-xpu-smi.sh` 即可补齐。

安装脚本还会准备 Lipsync 的 Python 环境，并从已安装的 `intel-driver-compiler-npu` 软件包补齐 NPU 编译器和加载库。已安装应用的电脑可以运行 `bash scripts/install-lipsync-npu-libs.sh` 补齐这两个库。

首次启动会按现机的设备和模型配置启动八项服务，下载或转换所需模型，并准备默认数字人形象。保持外网连接。参见[模型清单和版本说明](MODELS.md)。

```bash
cd "$HOME/digital-avatar-pth" &&
DEMO_AUTO_OPEN_BROWSER=false DEMO_STT_LANGUAGE=zh AI_SERVICE_TIMEOUT=1800 bash app/auto_start.sh
```

## 3. 导入场景并配置自动启动

保持首次启动进程运行，在第二个终端进入仓库并运行下列命令。脚本会校验包内 `avatar-assets/` 的六个 25 fps 原始视频，上传并向量化 186 份知识库文件，生成六套数字人形象，并预加载中英文 Kokoro 音色。

```bash
cd "$HOME/digital-avatar-pth" &&
app/thirdparty/node/bin/node scripts/provision-scenarios.mjs
```

导入完成后，在第一个终端按 Ctrl+C 停止首次启动进程。然后在 Ubuntu 桌面的终端中运行以下完整命令，启动酒店英文场景。AI 服务就绪后会打开 Google Chrome。出现提示时，请允许 `http://localhost:8080` 使用麦克风。

```bash
cd "$HOME/digital-avatar-pth" &&
AI_SERVICE_TIMEOUT=1800 python3 scripts/launch-scenario.py hotel_en
```

`AI_SERVICE_TIMEOUT=1800` 将每批 AI 服务的启动等待上限设为 1,800 秒（30 分钟）。要启动其他场景，请把命令末尾的 `hotel_en` 换成下表**场景参数**列中的值。如果仓库克隆到了其他位置，请将 `cd` 后面的路径改为实际路径。

| 场景 | 场景参数 | 知识库 | 启动脚本 |
| --- | --- | --- | --- |
| 酒店英文 | `hotel_en` | `Hotel-en-v1` | `start_avatar_hotel_en.sh` |
| 酒店简体中文 | `hotel_zh_cn` | `Hotel-zh-CN-v1` | `start_avatar_hotel_zh_cn.sh` |
| 医院英文 | `hospital_en` | `Hospital-en-v1` | `start_avatar_hospital_en.sh` |
| 医院繁体中文 | `hospital_zh_tw` | `MSSH-KB-v4-split` | `start_avatar_hospital_zh_tw.sh` |
| 火车站英文 | `train_station_en` | `Train-Station-en-v1.1` | `start_avatar_train_station_en.sh` |
| 火车站简体中文 | `train_station_zh_cn` | `Train-Station-zh-CN-v1.1` | `start_avatar_train_station_zh_cn.sh` |

**中文场景。** 使用简体或繁体中文场景前，请确认 Ubuntu 桌面已安装对应的语言支持和字体，以便 Chrome 正确显示中文。联网时打开**语言支持**，通过**安装/移除语言**添加所需的中文版本。需要用键盘输入中文时，再添加对应的输入源。Ubuntu 桌面的显示语言可以继续使用英文。[Ubuntu 语言安装指南](https://help.ubuntu.com/stable/ubuntu-help/prefs-language-install.html.zh-CN)。

手动验证通过后，可选择一个场景加入 GNOME 登录启动。Ubuntu 自动登录时，Chrome 可能要求解锁 GNOME 密钥环，请在目标电脑上配置。

配置 GNOME 登录启动时，请使用表中的同一场景参数。手动启动命令中的 `AI_SERVICE_TIMEOUT` 仅对该次启动生效。

```bash
cd "$HOME/digital-avatar-pth" &&
python3 scripts/configure-autostart.py hotel_en
```

## 4. 保持有线局域网，断开外网运行

联机验证通过后停止 Demo Studio。**只断开路由器的 WAN 外网，电脑仍通过网线连接路由器的 LAN 口，路由器继续开启 DHCP 并给电脑分配内网 IP。** 在 WAN 已断开的条件下重启电脑，重新启动场景。检查数字人连接、唤醒词和中英文语音问答，确认语音识别、知识库检索、生成回答、语音播放和口型同步均可工作。

## 发布验收

此部署包使用现有 Ubuntu 的应用源码与场景原文，首次启动和构建使用从工作区补齐的上游示例视频和界面素材。新机安装前参见[模型清单](MODELS.md)。
