# Changelog

## [v1.1.1] — 2026-12-22

- 普通版和离线版均使用系统安装的 Visual C++ v14 x64 运行库，最低版本为 14.51.36231。缺失或过旧时，在启动语音模块之前提示微软官方安装途径。
- 移除随包附带的 VC++、UCRT 和 Windows API Set 文件，恢复三个开源扩展使用的标准系统库名称。添加目录与 ZIP 检查，防止构建时重新带入。
- 旧版预编译附件撤下，源码标签保留。离线版继续包含全部本地模型。

## [v1.1.0] — 2026-12-22

- 增加独立离线版构建。包内含 Whisper tiny 和全部三套翻译模型，使用独立配置目录，支持空缓存解压验收。

- 修复缺配置无法启动、默认播放设备选择、实际采样率处理和流式重采样。WASAPI 仅捕获输出回环。
- 桌面端使用 PySide6，修复工作线程更新字幕、设备初始化错误被覆盖以及窗口销毁崩溃。
- 接通本地 Silero VAD、Whisper 和 Argos 翻译。识别与翻译模型按需校验下载，默认使用 CPU，支持预装与离线模式。
- 统一文件回放和实时处理流程，增加设备检查、离屏字幕验证、冷启动验收及 Windows 打包脚本。
- 自有代码切换至 [MITNC-1.0](LICENSE)。第三方组件和模型保留各自条款。

## 历史记录

以下为旧版发布时的说明。当前支持范围、依赖和已验证项目见 [README](README.md) 与[验收记录](docs/acceptance-report.md)。

## [v1.0.0] — 2026-07-04
### Added
- 零外部依赖发行版：双击即用，无需 Python/Ollama/CUDA
- 异步管线架构：4 级线程隔离（音频→VAD→ASR→UI），杜绝界面假死
- 内存水位线监控 + 自动 GC 触发（`MemoryMonitor`）
- 模型热卸载/热加载（`ModelLifecycleManager`，空闲 5 分钟自动释放显存）
- 内嵌离线翻译引擎（`BuiltinTranslator`，基于 ctranslate2 + OPUS-MT）
- 结构化日志系统 + 崩溃诊断导出
- SBOM 合规审查（`docs/SBOM.md`）

### Changed
- 许可证从 MIT 切换为 AGPL v3
- 翻译引擎从 Ollama（外部服务）替换为内嵌 ctranslate2（零外部依赖）
- 打包策略从 `--onefile`（3GB 失败）改为 `--onedir`（52MB 核心包 + 模型按需下载）
- config.yaml 默认引擎改为 `builtin`

### Fixed
- 音频回调被 ASR 推理阻塞导致丢帧（队列解耦）
- PyInstaller `sys._MEIPASS` 路径兼容性
- 翻译引擎语言代码大小写解析

## [早期开发记录]
### Added
- Initial MVP: system audio capture → VAD → ASR → translation → overlay
- WASAPI loopback audio capture (Windows 10/11)
- Silero VAD real-time speech segmentation
- faster-whisper ASR engine (GPU/CPU, INT8 quantization)
- PyQt6 transparent overlay window (12 themes, click-through, always-on-top)
- System tray icon with show/hide/quit menu
- 79 automated tests
