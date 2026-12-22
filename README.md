# SimulTransOverlay

Windows 实时字幕浮窗 · 1.1.1 · [MITNC-1.0](LICENSE)

播放视频、直播或会议时，把扬声器或耳机中的语音转成屏幕上的字幕。程序通过 WASAPI 捕获所选输出设备的声音，在本机完成识别、翻译和显示。默认使用 CPU、Whisper tiny、自动识别原声和中文字幕，无需 API 密钥。

## Windows x64 下载

**系统要求**　Windows 10/11 x64 与 Microsoft Visual C++ v14 x64 运行库 14.51.36231 或更高版本。已满足要求的电脑可直接使用。启动器会在加载语音模块前检查系统组件，缺失或过旧时会提示版本，不会自动下载或安装。

如需更新，请使用[微软官方下载页](https://learn.microsoft.com/zh-cn/cpp/windows/latest-supported-vc-redist)或[微软 x64 安装程序](https://aka.ms/vc14/vc_redist.x64.exe)。离线电脑可先在其他电脑上从微软取得安装程序，另行带入并按微软提示安装。启动时请使用最外层的 `SimulTransOverlay.exe`。

| 版本 | 适用场景 |
| --- | --- |
| [离线版 ZIP](https://github.com/luyi14-bits/SimulTransOverlay/releases/download/v1.1.1/SimulTransOverlay-1.1.1-Windows-x64-Offline.zip) | 自带识别和翻译模型，解压后首次启动也无需联网 |
| [普通版 ZIP](https://github.com/luyi14-bits/SimulTransOverlay/releases/download/v1.1.1/SimulTransOverlay-1.1.1-Windows-x64.zip) | 初始包较小，首次使用联网按需下载模型，可切换识别模型大小 |

两个版本都无需安装 Python。[发布页](https://github.com/luyi14-bits/SimulTransOverlay/releases/tag/v1.1.1)提供 SHA-256 校验文件。

## 启动

**离线版**的文件名以 `-Offline.zip` 结尾。完整解压，保留 `_internal`、`models` 和 `SimulTransOverlay.exe` 在同一目录，双击 EXE 即可开始。Whisper tiny、Silero VAD 和三套翻译模型均随包提供，首次启动无需联网。详见[离线版使用说明](docs/OFFLINE.md)。

**普通版**请完整解压 ZIP，保留同目录的 `_internal` 文件夹，双击 `SimulTransOverlay.exe`。首次使用需要联网获取模型，进度在字幕区显示。

两种版本都从用户选定的 Windows 播放设备读取声音。启动后请在播放器里播放带对白的内容。

**从仓库运行**时，在 Windows x64 安装 64 位 CPython 3.12，然后在项目根目录打开 PowerShell。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

首次启动不需要创建配置文件。普通版和源码运行时，默认 tiny 识别模型约 78 MB，首次英译中另需约 71 MB。日语转中文通过英语中转，还需下载约 117 MB 的日英模型。模型准备完成后可离线使用。模型来源和署名见[第三方声明](THIRD-PARTY-LICENSES.md)。

## 使用方法

- 拖动字幕上方的手柄移动窗口。字幕内容区域允许鼠标穿透，手柄上的“设置”和“×”可操作。
- 识别语种不稳定时，在“设置 → 语音识别”中指定英语、日语或中文。较大的模型通常更耗时。建议先用 tiny 和 CPU 验证。
- 字幕支持中英互译、日译英、日译中。同语种直接显示识别文字。无法翻译时，实时浮窗以“【原文】”标出识别结果。短句、背景音乐和不同口音都可能造成误识别或误译。
- 字号、主题、背景不透明度和历史条数保存后立即生效。切换播放设备、语种或模型后请重启应用。设备默认选择程序启动时的系统输出，应用不采集麦克风。
- Windows 快捷键可用时，`Ctrl + Shift + T` 显示或隐藏字幕，`Ctrl + Shift + Q` 退出。也可以使用系统托盘菜单。隐藏窗口时音频处理仍会继续，需要停止时请退出。

## 首次安装和排障

普通版模型缓存在 `%LOCALAPPDATA%\SimulTransOverlay\models`。个人配置写入同级的 `config.yaml`，轮转日志放在 `logs`。可以用 `SIMULTRANS_MODEL_DIR` 指定模型根目录。若旧配置无法读取，先备份再移走该配置，重启即可使用默认值。

离线版使用独立的 `%LOCALAPPDATA%\SimulTransOverlay-Offline` 存放设置与日志。模型始终从程序旁的 `models` 目录读取，缺失或损坏时请重新完整解压。

在项目根目录运行下列命令。第一条查看播放设备，第二条仅统计回环帧数。没有收到音频帧时，确认播放器和字幕应用使用同一输出设备，并在有声音时再测。设备断开或更换后请重启。

```powershell
.\.venv\Scripts\python.exe main.py --list-devices
.\.venv\Scripts\python.exe main.py --check-audio
.\.venv\Scripts\python.exe main.py --prepare en
.\.venv\Scripts\python.exe main.py --offline --input .\sample.wav --verify-overlay --report .\result.json
```

`--prepare en` 会预装当前识别模型及英语到当前目标语言所需的模型。可将 `en` 换为 `ja` 或 `zh`。若下载失败，检查 Hugging Face 及 Argos 的网络连接、磁盘空间和系统时间，再重试。`--offline` 或 `SIMULTRANS_OFFLINE=1` 禁止下载，缺失或校验失败会报错。

`--input` 需要替换为自己的本地媒体文件。`--verify-overlay` 会在后台检查 Qt 字幕内容。运行包同样接受这些参数，使用 `--report` 保存 JSON 结果。**文件回放报告包含原文及译文**，分享前请检查。日常实时模式不会把原始声音和字幕写进日志。设置页的“导出诊断信息”只导出软件版本和有限的模型与语言选项。

## 构建与验收

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q tests
.\build_release.ps1
.\.venv\Scripts\python.exe scripts\verify_release.py .\dist\releases\v1.1.1\SimulTransOverlay-1.1.1-Windows-x64.zip --cold-start --check-audio
```

构建脚本使用 Windows 自带的 .NET Framework 4.x 编译器生成外层启动器，在 `dist/releases/v1.1.1` 生成完整目录、ZIP 和 SHA-256 文件。重复构建可用 `-OutputDirectory` 指向新目录。`build/windows-payload` 是原始打包中间目录，含依赖附带的运行库，不可上传或分发。构建和归档阶段会分别检查运行目录与 ZIP，拒绝捆绑 VC++、UCRT、Windows API Set、重命名副本及其安装程序。

验收前可在解压目录执行 `.\SimulTransOverlay.exe --check-runtime --report runtime.json` 读取版本报告。针对没有新版系统运行库的测试机，可在隔离目录中使用 `scripts/verify_release.py` 提供的临时测试方式。该方式只验证临时副本的应用内核，不能替代对正常启动器的验收。

验收脚本需要 Windows SAPI 英语语音，直接将合成语音写入临时 WAV，无需扬声器播放。`--cold-start` 使用临时空缓存下载模型，随后离线验证。`--check-audio` 另行检查输出设备。需要运行真实模型的 pytest 用例时，先准备模型，再把 `SIMULTRANS_TEST_WAV` 指向清晰、简短的英语语音样本。未准备相应资源时相关用例会跳过。

### 制作离线包

在构建机上准备好 tiny 和三个 Argos 模型后，执行以下命令。准备模型阶段可能联网，离线打包脚本只读取已验证的本地文件。离线版用户无需执行这些命令。

```powershell
.\.venv\Scripts\python.exe -c "from src.model_manager import ModelManager; from src.translator import create_translator; ModelManager().download('tiny'); create_translator(source_lang='ja', target_lang='zh').prepare(); create_translator(source_lang='zh', target_lang='en').prepare()"
.\build_release.ps1 -Offline
.\.venv\Scripts\python.exe scripts\verify_release.py .\dist\releases\v1.1.1\SimulTransOverlay-1.1.1-Windows-x64-Offline.zip --offline-bundle --check-audio
```

验收脚本在中文路径下解压，使用空用户目录和本地拒绝代理检查首次启动、翻译方向、模型缺失行为以及是否发生 HTTP 连接尝试。离线版不会覆盖普通版构建产物。

[测试记录](docs/acceptance-report.md) · [项目状态](PIPELINE_KANBAN.md) · [依赖清单](docs/SBOM.md) · [更新记录](CHANGELOG.md)

## 许可

项目自有代码采用 [MITNC-1.0](LICENSE)（`LicenseRef-MITNC-1.0`），包含针对特定主体的使用限制。第三方组件、编解码器和模型各自保留原许可。对外分发运行包前请核对[第三方声明及二进制分发注意事项](THIRD-PARTY-LICENSES.md)。
