# Intel Edge AI Demo Studio 數位人

[English](README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md)

提供飯店、醫院和火車站的本機數位前台。每個場景有獨立的 System Prompt、知識庫原文和啟動設定。

**目前進度**　已用現役 Ubuntu 組裝原始碼部署候選包，包含六支啟動腳本、六份 System Prompt 和 186 份知識庫原文。正式發行前需在新 ACS-PTH 完成安裝，再斷開 WAN 驗證冷啟動。

## 部署環境

| 項目 | 基準規格 |
| --- | --- |
| 機種 | Avalue ACS-PTH |
| 處理器 | Intel Core Ultra X7 358H |
| 記憶體 | 最少 32 GB。需求規格為 DDR5，實際類型以機器物料清單為準。 |
| 儲存空間 | 至少 256 GB SSD，預留模型下載、轉換、前端建置及 KB 索引空間。 |
| 作業系統 | Ubuntu Desktop 24.04.4 LTS，amd64 |
| 核心與 GPU 核心驅動 | `6.17.0-29-generic`、`xe` |
| Intel NPU | `1.33.0.20260529-26625960453~ubuntu24.04` |
| Intel GPU 和 Level Zero | Intel OpenCL/GPU 執行環境 `26.27.39122.14-1~24.04~ppa1`，Level Zero loader `1.27.0-1~24.04~ppa2`。完整基準見 [packages.lock](packages.lock)。 |
| OpenVINO | 引擎、輔助服務、Lip Sync 和 Piper 使用 `2026.2.1`。STT、Kokoro 及 OVMS、Whisper 模型匯出環境使用 `2026.2.0`，匯出環境使用 OpenVINO Tokenizers `2026.2.0.0`。 |
| OpenVINO Model Server | `2026.2.0.5e9dcfc46` |
| Chrome 和 Node.js | Chrome Stable `153.0.8010.52-1`，Node.js `22.18.0` |

## 0. 在 Ubuntu 取得原始碼

在目標 Ubuntu 電腦上，直接 clone 公開儲存庫 `main` 分支的目前版本。

```bash
sudo apt-get update
sudo apt-get install -y git
git clone --branch main https://github.com/Avalue-Technology/digital-avatar-pth.git "$HOME/digital-avatar-pth"
cd "$HOME/digital-avatar-pth"
ls scripts/install-system.sh
```

後續安裝指令都在 clone 的目錄執行。如果需要固定版本，開啟 [Digital Avatar Releases](https://github.com/Avalue-Technology/digital-avatar-pth/releases/tag/v0.1.0-rc.1)，從 **Assets** 下載 `digital-avatar-acs-pth-source.tar.gz`，放到 Ubuntu 家目錄，再執行以下指令。

```bash
tar -xzf "$HOME/digital-avatar-acs-pth-source.tar.gz" -C "$HOME"
cd "$HOME/digital-avatar-acs-pth"
```

後續安裝指令都在解壓後的目錄執行。

## 1. 連外並安裝系統套件

以網路線將電腦接到有啟用 DHCP 的路由器 LAN 埠，第一次安裝時路由器 WAN 埠必須接上網際網路。保持連外，直到建置、模型下載及轉換、KB 向量化、Avatar skin 建立和連外驗收都完成。

Ubuntu 套件由官方來源或對應 [Ubuntu 套件快照](https://ubuntu.com/server/docs/how-to/software/snapshot-service/) 取得。GPU 和 Level Zero 套件使用核准的 Intel 套件來源，NPU 套件見 [Intel NPU 官方發布](https://github.com/intel/linux-npu-driver/releases/tag/v1.33.0)。固定版本的 Chrome 從已設定的 Chrome 套件庫或可信任的原始套件封存檔取得。

加入 Intel GPU PPA、更新套件索引，並下載固定版本的 NPU 和 Chrome 套件。請在儲存庫或解壓後的目錄執行下列指令。 [Intel GPU 安裝說明](https://dgpu-docs.intel.com/installation-guides/installing-packages-from-the-intel-ppa.html)

```bash
sudo apt-get update &&
sudo apt-get install -y ca-certificates curl software-properties-common &&
sudo add-apt-repository -y ppa:kobuk-team/intel-graphics &&
sudo apt-get update &&
bash scripts/get-npu-debs.sh &&
bash scripts/get-chrome-deb.sh
```

### ACS-PTH 全新安裝建議

如果打算沿用 Ubuntu 24.04 目前執行的核心，直接使用下列兩個選項。`uname -r` 會顯示目前的核心版本。APT 會從已設定的套件來源選擇可用的 Ubuntu 和 Intel GPU 套件版本。

```bash
uname -r
bash scripts/install-system.sh --check --keep-running-kernel --use-apt-candidates
```

看到 `APT simulation passed` 後再執行安裝。`--check` 和 `--apply` 必須使用相同的選項。

```bash
bash scripts/install-system.sh --apply --keep-running-kernel --use-apt-candidates
```

### 何時調整選項

| 安裝目標 | `--check` 和 `--apply` 後面的選項 |
| --- | --- |
| 沿用目前的核心，使用 APT 可用版本 | `--keep-running-kernel --use-apt-candidates` |
| 沿用目前的核心，使用鎖定的套件版本 | `--keep-running-kernel` |
| 安裝指定的 `6.17.0-29-generic` 核心，使用 APT 可用版本 | `--use-apt-candidates` |
| 依 `packages.lock` 重現完整的鎖定版本，包含 `6.17.0-29-generic` | 無須額外選項 |

`--keep-running-kernel` 會略過五個指定的核心套件。`--use-apt-candidates` 仍要求 Chrome 和 Intel NPU 套件使用鎖定版本。省略 `--keep-running-kernel` 時，核心套件也仍須使用指定版本。

若檢查對 Ubuntu 或 Intel GPU 套件顯示 `Exact versions unavailable`，且可接受目前套件來源的版本，請在兩條指令都加上 `--use-apt-candidates`。必須維持鎖定版本的套件，請將核對過的 `.deb` 放入 `debs/`，或把其他資料夾路徑當作兩條指令的最後一個參數。若出現 `Packages without an APT candidate` 或相依性錯誤，請檢查 Ubuntu 和 Intel GPU 套件來源，重新執行 `--check` 後再安裝。

安裝完成後，重新開機進入預定的核心，再以桌面使用者登入。確認執行中的核心、裝置存取權限及使用者群組後，再安裝應用程式。請保留 `--apply` 輸出的套件版本，並在目標電腦驗證這組核心與套件版本下的 GPU 和 NPU 運作情況。

```bash
uname -r
id -nG
ls -l /dev/dri/renderD* /dev/accel/accel*
google-chrome --version
```

### 在 Ubuntu 安裝 Google Chrome

Ubuntu Desktop 預設未內附 Google Chrome。系統安裝腳本會透過 APT 安裝指定版本的 amd64 Chrome。若套件庫和本機資料夾都沒有該版本，腳本會嘗試從 Google 下載。也可以在執行系統安裝前單獨安裝 Chrome：

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl
bash scripts/get-chrome-deb.sh
sudo apt-get install ./debs/google-chrome-stable_153.0.8010.52-1_amd64.deb
google-chrome --version
```

場景啟動腳本與 GNOME 自動啟動會在 AI 服務就緒後直接開啟 Google Chrome。桌面預設瀏覽器設定可照常保留。若找不到 Chrome，啟動腳本會顯示展示網址，供手動開啟。

若 Google 已停止提供指定版本，請從可信來源取得原始安裝包。通用的 `current` 下載連結會隨正式版本更新。 [Google Chrome installation guide](https://support.google.com/chrome/answer/95346?hl=en).

## 2. 建置應用程式並下載模型

以桌面使用者在組裝完成的儲存庫執行下列指令。應用程式使用內附 Node.js 和 Worker 安裝流程。參見 [Demo Studio 上游安裝說明](https://github.com/open-edge-platform/edge-developer-kit-reference-scripts/blob/main/samples/ai/edge-ai-demo-studio/README.md)。

```bash
bash scripts/install-app.sh
```

應用程式安裝會下載固定版本的 Qwen3.5 4B INT4 並驗證所有模型檔案。已安裝的電腦可執行 `bash scripts/install-qwen35-model.sh` 驗證並沿用本機模型。參見[模型來源與校驗值](MODELS.md)。

應用程式安裝會將已測試的 Intel XPU-SMI 1.3.6 解壓到 `app/thirdparty`。Demo Studio 啟動服務時會優先使用該版本。已安裝的電腦更新儲存庫後，執行一次 `bash scripts/install-xpu-smi.sh` 即可補齊。

安裝腳本也會準備 Lipsync 的 Python 環境，並從已安裝的 `intel-driver-compiler-npu` 套件補齊 NPU 編譯器與載入程式的函式庫。已安裝的電腦可執行 `bash scripts/install-lipsync-npu-libs.sh` 補齊這兩個檔案。

首次啟動依實機的裝置與模型設定啟動八項服務，下載或轉換所需模型並建立預設 Avatar。請維持外網連線。參見[模型清單及版本說明](MODELS.md)。

```bash
cd "$HOME/digital-avatar-pth" &&
DEMO_AUTO_OPEN_BROWSER=false DEMO_STT_LANGUAGE=zh AI_SERVICE_TIMEOUT=1800 bash app/auto_start.sh
```

## 3. 匯入場景並設定自動啟動

讓首次啟動程序持續執行，在第二個終端進入儲存庫並執行下列指令。腳本會核對包內 `avatar-assets/` 的六支 25 fps 原始影片，匯入並向量化 186 份知識庫文件、產生六套 Avatar skin，並預載中英文 Kokoro voice。

```bash
cd "$HOME/digital-avatar-pth" &&
app/thirdparty/node/bin/node scripts/provision-scenarios.mjs
```

匯入完成後，在第一個終端機按 Ctrl+C 停止首次啟動程序。接著在 Ubuntu 桌面的終端機執行以下完整指令，啟動飯店英文場景。AI 服務就緒後會開啟 Google Chrome。出現提示時，請允許 `http://localhost:8080` 使用麥克風。

```bash
cd "$HOME/digital-avatar-pth" &&
AI_SERVICE_TIMEOUT=1800 python3 scripts/launch-scenario.py hotel_en
```

`AI_SERVICE_TIMEOUT=1800` 將每批 AI 服務的啟動等候上限設為 1,800 秒（30 分鐘）。要啟動其他場景，請把指令最後的 `hotel_en` 換成下表**場景參數**欄的值。若儲存庫複製到其他位置，請將 `cd` 後方的路徑改為實際位置。

| 場景 | 場景參數 | 知識庫 | 啟動腳本 |
| --- | --- | --- | --- |
| 飯店英文 | `hotel_en` | `Hotel-en-v1` | `start_avatar_hotel_en.sh` |
| 飯店簡體中文 | `hotel_zh_cn` | `Hotel-zh-CN-v1` | `start_avatar_hotel_zh_cn.sh` |
| 醫院英文 | `hospital_en` | `Hospital-en-v1` | `start_avatar_hospital_en.sh` |
| 醫院繁體中文 | `hospital_zh_tw` | `MSSH-KB-v4-split` | `start_avatar_hospital_zh_tw.sh` |
| 火車站英文 | `train_station_en` | `Train-Station-en-v1.1` | `start_avatar_train_station_en.sh` |
| 火車站簡體中文 | `train_station_zh_cn` | `Train-Station-zh-CN-v1.1` | `start_avatar_train_station_zh_cn.sh` |

**中文場景。** 執行簡體或繁體中文場景前，請確認 Ubuntu 桌面已安裝對應的語言支援和字型，讓 Chrome 能正確顯示中文。連網時開啟**語言支援**，透過**安裝／移除語言**加入所需的中文版本。需要用鍵盤輸入中文時，再加入對應的輸入來源。Ubuntu 桌面的顯示語言可繼續使用英文。[Ubuntu 語言安裝指南](https://help.ubuntu.com/stable/ubuntu-help/prefs-language-install.html.en)。

手動驗證通過後，可選一個場景加入 GNOME 登入啟動。Ubuntu 自動登入時 Chrome 可能會要求解鎖 GNOME keyring，請在目標電腦上設定。

設定 GNOME 登入啟動時，請使用表中的同一個場景參數。手動啟動指令中的 `AI_SERVICE_TIMEOUT` 只套用於該次啟動。

```bash
cd "$HOME/digital-avatar-pth" &&
python3 scripts/configure-autostart.py hotel_en
```

## 4. 保留有線 LAN，離線執行

連外驗收通過後，停止 Demo Studio。**只拔掉路由器的 WAN 外網線。電腦繼續以網路線接在路由器 LAN 埠，路由器保持啟用 DHCP 並派發內網 IP。** 在 WAN 已斷開的情況下重開機，再啟動場景。檢查 Avatar 連線、喚醒詞以及中英文語音問答，確認語音辨識、KB 檢索、回答生成、語音播放和嘴型同步都能執行。

## 發行驗收

這個部署包採用現役 Ubuntu 的應用程式原始碼與場景文件。首次啟動及建置所需的上游範例影片和介面素材由工作區補齊。新機安裝前請參閱[模型清單](MODELS.md)。
