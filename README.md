# Digital Avatar for Intel Edge AI Demo Studio

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md)

The deployment runs a local Digital Avatar for hotel, hospital, and railway station reception. Each scenario comes with its own system prompt, knowledge base documents, and launch settings.

**Release status.** Source deployment candidate assembled from the running Ubuntu demo. It contains six launchers, six system prompts, and 186 KB documents. Validate the install on a clean ACS-PTH and repeat it with WAN disconnected before adding a release tag.

## Target system

| Item | Deployment baseline |
| --- | --- |
| PC | Avalue ACS-PTH |
| Processor | Intel Core Ultra X7 358H |
| Memory | 32 GB minimum. DDR5 is the requested system configuration. Verify the memory type against the actual unit's bill of materials. |
| Storage | 256 GB SSD minimum. Allow space for local model downloads, converted artifacts, the frontend build, and KB indexes. |
| Operating system | Ubuntu Desktop 24.04.4 LTS, amd64 |
| Kernel and GPU kernel driver | `6.17.0-29-generic`, `xe` |
| Intel NPU packages | `1.33.0.20260529-26625960453~ubuntu24.04` |
| Intel GPU and Level Zero | Intel OpenCL/GPU runtime `26.27.39122.14-1~24.04~ppa1`, Level Zero loader `1.27.0-1~24.04~ppa2`. See [packages.lock](packages.lock) for the full baseline. |
| OpenVINO | `2026.2.1` for the engine, helper, Lip Sync, and Piper. STT, Kokoro, and the OVMS and Whisper export environments use `2026.2.0`. The export environments use OpenVINO Tokenizers `2026.2.0.0`. |
| OpenVINO Model Server | `2026.2.0.5e9dcfc46` |
| Chrome and Node.js | Chrome stable `153.0.8010.52-1`, Node.js `22.18.0` |

## 0. Get the source on Ubuntu

On the target Ubuntu PC, clone the current source from the public `main` branch.

```bash
sudo apt-get update
sudo apt-get install -y git
git clone --branch main https://github.com/Avalue-Technology/digital-avatar-pth.git "$HOME/digital-avatar-pth"
cd "$HOME/digital-avatar-pth"
ls scripts/install-system.sh
```

Run the remaining installation commands from the cloned directory. If you prefer the fixed release package, open [Digital Avatar Releases](https://github.com/Avalue-Technology/digital-avatar-pth/releases/tag/v0.1.0-rc.1), download `digital-avatar-acs-pth-source.tar.gz` from **Assets**, and save it to your Ubuntu home directory. Then run:

```bash
tar -xzf "$HOME/digital-avatar-acs-pth-source.tar.gz" -C "$HOME"
cd "$HOME/digital-avatar-acs-pth"
```

Run the remaining installation commands from the extracted directory.

## 1. Connect the PC and install system packages

Use wired Ethernet from the PC to a LAN port on a router with DHCP enabled. Connect the router's WAN port to the Internet for the entire first installation. Keep the Internet connection until the app builds, all required model downloads and conversions finish, the knowledge bases are embedded, the avatar skins are created, and online testing passes.

Start with Ubuntu Desktop 24.04.4 LTS and refresh the package lists. Use the Ubuntu archive or a matching [Ubuntu package snapshot](https://ubuntu.com/server/docs/how-to/software/snapshot-service/) for the pinned Ubuntu packages. Use approved Intel sources for GPU and Level Zero packages and the [Intel NPU driver release](https://github.com/intel/linux-npu-driver/releases/tag/v1.33.0) for the NPU packages. Obtain the pinned Chrome package from the configured Google Chrome repository or an approved archive of the original package.

Add the Intel GPU PPA, refresh the package lists, and download the pinned NPU and Chrome packages. Run these commands from the repository or extracted package directory. [Intel GPU installation](https://dgpu-docs.intel.com/installation-guides/installing-packages-from-the-intel-ppa.html)

```bash
sudo apt-get update &&
sudo apt-get install -y ca-certificates curl software-properties-common &&
sudo add-apt-repository -y ppa:kobuk-team/intel-graphics &&
sudo apt-get update &&
bash scripts/get-npu-debs.sh &&
bash scripts/get-chrome-deb.sh
```

### Recommended for a fresh ACS-PTH installation

If you plan to keep the kernel that is already running on Ubuntu 24.04, use both options shown below. `uname -r` shows the running kernel. APT selects the available Ubuntu and Intel GPU package versions from the configured repositories.

```bash
uname -r
bash scripts/install-system.sh --check --keep-running-kernel --use-apt-candidates
```

Continue with installation only after the check reports `APT simulation passed`. Use the same options for `--check` and `--apply`.

```bash
bash scripts/install-system.sh --apply --keep-running-kernel --use-apt-candidates
```

### When to change the options

| Goal | Options to pass after `--check` and `--apply` |
| --- | --- |
| Keep the running kernel and use available APT package versions | `--keep-running-kernel --use-apt-candidates` |
| Keep the running kernel and use pinned package versions | `--keep-running-kernel` |
| Install the pinned `6.17.0-29-generic` kernel and use available APT package versions | `--use-apt-candidates` |
| Reproduce the pinned package set in `packages.lock`, including `6.17.0-29-generic` | No additional options |

`--keep-running-kernel` skips the five explicitly pinned kernel packages. `--use-apt-candidates` still requires the pinned Chrome and Intel NPU packages, plus the pinned kernel packages if you omit `--keep-running-kernel`.

If the check reports `Exact versions unavailable` for Ubuntu or Intel GPU packages and you can use current repository versions, add `--use-apt-candidates` to both commands. For packages that must remain pinned, supply verified `.deb` files in `debs/` or pass another directory as the final argument to both commands. If the check reports `Packages without an APT candidate` or a dependency error, review the Ubuntu and Intel GPU package sources and rerun `--check` before installing.

After installation, reboot into the intended kernel and sign in as the desktop user. Check the running kernel, device access, and group membership before installing the application. Save the package versions printed by `--apply`. Confirm GPU and NPU operation on the target PC with the kernel and package versions you installed.

```bash
uname -r
id -nG
ls -l /dev/dri/renderD* /dev/accel/accel*
google-chrome --version
```

### Install Google Chrome on Ubuntu

Ubuntu Desktop does not bundle Google Chrome. The system installer installs the pinned amd64 Chrome package through APT. If it is absent from APT and the local package directory, the install step tries to fetch the exact version from Google. To download and install Chrome separately before running the system installer, use:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl
bash scripts/get-chrome-deb.sh
sudo apt-get install ./debs/google-chrome-stable_153.0.8010.52-1_amd64.deb
google-chrome --version
```

Scenario launchers and GNOME autostart open Google Chrome directly after the AI services are ready. You can keep your desktop's default browser setting. If Chrome is unavailable, the launcher prints the demo URL for manual access.

If Google no longer serves the pinned build, supply the original package from an approved archive. The generic `current` download tracks a moving release. [Google Chrome installation guide](https://support.google.com/chrome/answer/95346?hl=en).

## 2. Build the app and warm every model

From the assembled repository, run the application stage as the desktop user. The app builds with its bundled Node.js and pinned worker setup. See the [upstream Demo Studio setup](https://github.com/open-edge-platform/edge-developer-kit-reference-scripts/blob/main/samples/ai/edge-ai-demo-studio/README.md).

```bash
bash scripts/install-app.sh
```

Application setup downloads and verifies the pinned Qwen3.5 4B INT4 model. On an existing installation, run `bash scripts/install-qwen35-model.sh` to verify and reuse the local model. See [model sources and checksums](MODELS.md).

The installer extracts the tested Intel XPU-SMI 1.3.6 build into `app/thirdparty`. Demo Studio gives it priority when launching services. On an existing installation, run `bash scripts/install-xpu-smi.sh` once after updating the repository.

The installer also prepares the Lipsync Python environment and supplies its NPU compiler and loader from the installed `intel-driver-compiler-npu` package. On an existing installation, run `bash scripts/install-lipsync-npu-libs.sh` to add the libraries to the Lipsync environment.

The bootstrap starts all eight workers with the captured device and model settings. It downloads or converts missing models and prepares the default sample skin. Keep WAN connected. See the [model inventory and version caveats](MODELS.md).

```bash
cd "$HOME/digital-avatar-pth" &&
DEMO_AUTO_OPEN_BROWSER=false DEMO_STT_LANGUAGE=zh AI_SERVICE_TIMEOUT=1800 bash app/auto_start.sh
```

## 3. Restore scenario data and test automatic startup

While the bootstrap is running, open a second terminal in the repository and run the command below. It verifies the six 25 fps videos included in `avatar-assets/`, uploads and embeds the 186 KB files, generates the six skins, and preloads English and Chinese Kokoro voices.

```bash
cd "$HOME/digital-avatar-pth" &&
app/thirdparty/node/bin/node scripts/provision-scenarios.mjs
```

When provisioning completes, press Ctrl+C in the bootstrap terminal. In a terminal on the Ubuntu desktop, run the following command to start the English hotel scenario. Google Chrome opens when the AI services are ready. When prompted, allow microphone access for `http://localhost:8080`.

```bash
cd "$HOME/digital-avatar-pth" &&
AI_SERVICE_TIMEOUT=1800 python3 scripts/launch-scenario.py hotel_en
```

`AI_SERVICE_TIMEOUT=1800` gives each batch of AI services up to 1,800 seconds (30 minutes) to start. To launch another scenario, replace the final argument `hotel_en` with a value from the **Scenario argument** column. If you cloned the repository elsewhere, use its actual path in the `cd` command.

| Scenario | Scenario argument | Knowledge base | Launcher |
| --- | --- | --- | --- |
| Hotel / English | `hotel_en` | `Hotel-en-v1` | `start_avatar_hotel_en.sh` |
| Hotel / Simplified Chinese | `hotel_zh_cn` | `Hotel-zh-CN-v1` | `start_avatar_hotel_zh_cn.sh` |
| Hospital / English | `hospital_en` | `Hospital-en-v1` | `start_avatar_hospital_en.sh` |
| Hospital / Traditional Chinese | `hospital_zh_tw` | `MSSH-KB-v4-split` | `start_avatar_hospital_zh_tw.sh` |
| Railway station / English | `train_station_en` | `Train-Station-en-v1.1` | `start_avatar_train_station_en.sh` |
| Railway station / Simplified Chinese | `train_station_zh_cn` | `Train-Station-zh-CN-v1.1` | `start_avatar_train_station_zh_cn.sh` |

**Chinese scenarios.** Before running a Simplified or Traditional Chinese scenario, make sure Ubuntu Desktop has the corresponding language support and fonts so Chrome can display Chinese text. While online, open **Language Support** and use **Install / Remove Languages** to add the Chinese variant you need. Add the matching input source if you want to type in Chinese. The Ubuntu desktop display language can stay in English. [Ubuntu language installation guide](https://help.ubuntu.com/stable/ubuntu-help/prefs-language-install.html.en).

Optional GNOME autostart after manual validation. Install one launcher for the scenario you want at each login. Chrome may request the GNOME keyring password during automatic login. Configure the keyring on the target machine.

Use the same scenario argument from the table when configuring GNOME autostart. The `AI_SERVICE_TIMEOUT` setting in the manual launch command applies only to that launch.

```bash
cd "$HOME/digital-avatar-pth" &&
python3 scripts/configure-autostart.py hotel_en
```

## 4. Run offline with the wired LAN connected

After the online test passes, stop Demo Studio. **Unplug only the router's WAN connection. Keep the PC connected to a router LAN port by Ethernet, and leave DHCP enabled so the PC still receives a local IP address.** Restart the machine with WAN disconnected and start the scenario again. Verify that the Avatar connects, the wake word starts recording, and at least one spoken question in each language goes through speech recognition, KB retrieval, answer generation, speech playback, and lip sync. An active session that survives WAN removal is useful evidence, and a fresh startup with WAN already disconnected also tests whether all local assets are ready.

## Release verification

This package uses the current Ubuntu application source and scenario text. It uses the upstream sample clip and UI artwork restored from the workspace for first startup and build. See [model inventory](MODELS.md) before installing on a clean machine.
