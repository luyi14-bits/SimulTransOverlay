# SimulTransOverlay 1.1.1 软件物料清单

本清单记录 Windows x64、CPython 3.12.16 环境中的实测版本。项目自有代码采用 [MITNC-1.0](../LICENSE)（`LicenseRef-MITNC-1.0`），第三方代码、原生库和模型各自沿用上游条款。具体来源与署名见[第三方声明](../THIRD-PARTY-LICENSES.md)。

## 运行时依赖

版本来自本机安装元数据。[运行时依赖文件](../requirements.txt)对部分包允许版本范围，其他构建应读取对应的 `inventory.json`。

| 组件 | 实测版本 | 上游许可 | 用途 |
| --- | --- | --- | --- |
| CPython | 3.12.16 | PSF 及随附声明 | 解释器 |
| PySide6-Essentials、shiboken6 | 6.10.3 | LGPL-3.0-only 或 GPL-2.0-only 或 GPL-3.0-only | Qt 桌面界面和绑定 |
| PyAudioWPatch | 0.2.12.9 | Apache-2.0，另含 PyAudio 和 PortAudio 声明 | WASAPI 回环 |
| NumPy | 2.2.6 | BSD-3-Clause，另含 OpenBLAS 等声明 | 音频数组 |
| av（PyAV） | 16.1.0 | BSD-3-Clause，FFmpeg 及编解码器单独核对 | 音频处理 |
| faster-whisper | 1.2.1 | MIT | Whisper 识别和 Silero VAD 资源 |
| onnxruntime | 1.22.1 | MIT，另附 ThirdPartyNotices.txt | 语音活动检测 |
| ctranslate2 | 4.9.4 | MIT | 识别和翻译推理 |
| huggingface-hub | 0.36.2 | Apache-2.0 | 识别模型获取 |
| tokenizers | 0.23.3 | Apache-2.0 | Whisper 分词 |
| sentencepiece | 0.2.3 | Apache-2.0 | 翻译分词 |
| PyYAML | 6.0.5 | MIT | 配置解析 |
| requests | 2.34.2 | Apache-2.0 | 模型下载 |
| psutil | 7.2.2 | BSD-3-Clause | 资源监控 |
| httpx | 0.29.0 | BSD-3-Clause | HTTP 客户端 |

[构建依赖](../requirements-dev.txt)中的 PyInstaller 6.22.3 使用 GPL-2.0-or-later，启动器附带打包例外。pytest 等测试工具不属于应用运行依赖。

## Windows 运行库边界

Windows 10/11 提供 UCRT、API Set 与 .NET Framework 4.x。系统需要另有 Microsoft Visual C++ v14 x64 运行库 14.51.36231 或以上。应用不随包提供运行库或安装程序。打包工具使用 pefile 2024.8.26 和 delvewheel 1.13.4，分别用于检查依赖和恢复系统库名称。清单与许可说明见[源码与运行库说明](RELEASE-SOURCES.md)。

## 模型和缓存

| 资产 | 来源与版本 | 获取方式和许可 |
| --- | --- | --- |
| Silero VAD | `faster_whisper/assets/silero_vad_v6.onnx` | 随 faster-whisper 提供，Silero Team，MIT |
| Whisper | SYSTRAN 的 tiny、base、small、medium | 按需下载，四个模型卡均标 MIT。仓库、固定修订号和文件摘要见 [ASR 清单](../src/asr_models.json) |
| 英 → 中、中 → 英 | Argos 1.9 | 按需下载。两个 README 均注明原 OPUS 模型采用 CC BY 4.0 |
| 日 → 英 | Argos 1.1 | 按需下载。[Argos 模型清单](https://community.libretranslate.com/t/model-licenses-for-argos-translate/2442)将日英 1.1 的训练工作列为 CC0，原 README 保留其他来源署名。日 → 中经英语中转 |

Silero 文件实测 SHA-256 为 `4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2`。
普通版的 Whisper 和 Argos 权重独立缓存，默认根目录为 `%LOCALAPPDATA%\SimulTransOverlay\models`，可用 `SIMULTRANS_MODEL_DIR` 指定。Argos 的归档校验值与解包清单见[翻译模型管理模块](../src/translation_models.py)，上游 README 与 metadata.json 随模型保留。

离线版将 Whisper tiny 和三份 Argos 模型的 21 个校验文件写到程序旁的 `models`，另随包提供 Silero VAD、Whisper 的 MIT 许可文本。保留 Argos 原始 README 与 metadata.json。模型清单与复制校验见[离线打包脚本](../scripts/bundle_models.py)。

## 生成构建清单

在项目根目录使用构建所用的 Python 环境，生成 onedir 后、压缩前运行以下命令。

```powershell
.venv\Scripts\python.exe scripts\collect_notices.py dist\releases\v1.1.1\SimulTransOverlay\third-party
```

[收集脚本](../scripts/collect_notices.py)离线遍历当前平台生效的运行依赖，另收录 CPython 和 PyInstaller。它复制安装包附带的许可和声明，在 `inventory.json` 记录名称、版本、相对路径与文件 SHA-256。脚本不下载模型，也不读取用户模型缓存。

本次实测覆盖 37 个组件，复制安装环境中的 44 份文件，并补入以下 6 份上游原文。PySide6-Essentials 和 shiboken6 共用同一组 Qt 文本。

| 组件 | 上游标签 | 补充原文 |
| --- | --- | --- |
| [Qt for Python](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/LICENSES?h=v6.10.3) | v6.10.3 | LGPL-3.0-only、GPL-3.0-only、GPL-2.0-only |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2/blob/v4.9.4/LICENSE) | v4.9.4 | MIT |
| [SentencePiece](https://github.com/google/sentencepiece/blob/v0.2.3/LICENSE) | v0.2.3 | Apache-2.0 |
| [Tokenizers](https://github.com/huggingface/tokenizers/blob/v0.23.3/LICENSE) | v0.23.3 | Apache-2.0 |

[来源清单](../scripts/third_party_notices/sources.json)保留每份原文对应的包名、版本、网址和 SHA-256。脚本仅在已安装版本一致时复制到 `upstream/`，版本不匹配时提示并跳过，摘要不符时中止。升级相关依赖时请同步核对清单。

对外分发二进制前仍需核实相应源码提供方式和实际打入的 DLL，尤其是 PyAV wheel 中的 FFmpeg 8.0.1、x264、x265、OpenH264，以及 CTranslate2 wheel 中的 NVIDIA cuDNN 和 Intel OpenMP。
