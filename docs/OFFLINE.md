# SimulTransOverlay 离线版 1.1.1

**系统要求**　Windows 10/11 x64 与 Microsoft Visual C++ v14 x64 运行库 14.51.36231 或更高版本。已满足要求的电脑可直接使用。启动器会在加载语音模块前检查系统组件，缺失或过旧时会提示版本，不会自动下载或安装。

如需更新，请使用[微软官方下载页](https://learn.microsoft.com/zh-cn/cpp/windows/latest-supported-vc-redist)或[微软 x64 安装程序](https://aka.ms/vc14/vc_redist.x64.exe)。离线电脑可先在其他电脑上从微软取得安装程序，另行带入并按微软提示安装。启动时请使用最外层的 `SimulTransOverlay.exe`。

完整解压 ZIP 后，双击同一目录中的 `SimulTransOverlay.exe`，然后在播放器中播放有对白的内容。字幕窗口会自动读取默认扬声器或耳机的声音。系统运行库就绪后，首次启动也无需联网、安装 Python、填写密钥或导入模型。

请将 `SimulTransOverlay.exe`、`_internal` 和 `models` 保持在同一目录。换电脑或移动位置时复制整个文件夹。如果程序提示某个模型缺失或损坏，请重新完整解压到新目录。

## 字幕设置

- 默认识别原声语言并显示中文。看英语或日语视频时，可以在“设置 → 语音识别”里指定原声语言，减少短句误判。
- 支持英译中、中译英、日译英、日译中。日译中通过英语中转。原声和目标语种相同就显示识别结果。
- 拖动字幕上方的手柄可移动窗口。字号、背景透明度和历史条数保存后立即生效。更换设备或语种后请重启。
- 没有字幕时，先检查“设置 → 音频”里选中的播放设备是否与播放器一致。设备切换后需要重启。应用只捕获播放声音，不使用麦克风。
- 快捷键可用时，`Ctrl + Shift + T` 隐藏或显示字幕，`Ctrl + Shift + Q` 退出。隐藏窗口时仍会处理音频，可点击手柄上的“×”彻底退出。

## 包内模型

| 用途 | 模型 |
| --- | --- |
| 语音检测 | Silero VAD v6 |
| 多语种识别 | faster-whisper tiny，默认 CPU int8 |
| 英语与中文互译 | Argos en→zh 1.9、zh→en 1.9 |
| 日语翻译 | Argos ja→en 1.1 以及内置英中模型 |

离线版固定从程序旁的 `models` 目录读取识别和翻译模型。缺失或校验失败时不会联网补下载。用户设置和运行日志单独保存在 `%LOCALAPPDATA%\SimulTransOverlay-Offline`，与普通版分离。实时模式不保存声音和字幕。

自有程序代码采用 [MITNC-1.0](LICENSE)。模型、运行库与编解码器保留各自的许可和署名，详见[第三方声明](THIRD-PARTY-LICENSES.md)和模型目录内的说明。原生组件的源码和替换方法见包内 `third-party/RELEASE-SOURCES.md`。
