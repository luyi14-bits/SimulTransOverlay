# SimulTransOverlay 1.1.1 验收记录

2026-12-22，Windows x64、CPython 3.12.16、CPU int8。自有代码采用 [MITNC-1.0](../LICENSE)。普通版与离线版均使用系统 Visual C++ 运行库。14.51.36231.0 是本次构建选择的最低版本。

| 检查 | 结果 |
| --- | --- |
| 源码回归 | 配备本地模型和英语测试样本后，140 项通过，未跳过。 |
| 发布包 | 普通版 135,309,856 字节、360 个文件，离线版 468,285,645 字节、382 个文件。两个 ZIP 的 CRC、SHA-256、37 项第三方清单及对应声明文件校验通过。 |
| 运行库扫描 | 解压目录和最终 ZIP 均通过文件名、PE 元数据及普通和延迟导入检查。未发现 VC++ 运行库、其安装程序、UCRT、API Set DLL 或残留的私有运行库导入。 |
| 启动检查 | 两个发布版启动器都在本机检测到 14.30.30708.0，加载 Python 前以退出码 2 提示升级。独立启动器测试覆盖组件缺失、混装、最低版本和更高版本，以及命令行参数、工作目录和退出码传递。 |
| 普通版 | 在空缓存中下载并校验 tiny 和英译中模型。处理 Windows SAPI 合成英语，133 个音频块无丢弃，生成 4 条中文字幕，离屏 Qt 浮窗末条与报告一致。 |
| 离线版 | 在临时用户环境下从包内加载模型。相同样本得到 4 条中文字幕，133 个音频块无丢弃。识别和翻译权重分别缺失时均明确报错。测试代理未收到 HTTP 连接，未写用户模型缓存。 |
| 语言方向 | 离线版加载全部 4 个方向。从 ZIP 另行提取并核对 21 个模型文件，实际用文本测试英译中、中译英、日译英和日译中。日语“今日はいい天気です。”翻译为“今天天气不错。”完整语音链路覆盖英译中。 |
| 音频采集 | 两版在独立回环测试中分别收到 153,600 帧，192 kHz 双声道。仅统计帧数，未识别或保存当前播放内容。 |

### 测试环境和边界

未更新本机系统组件。先检查原始 ZIP 和发布版启动器，再将 6 个已核对签名和 SHA-256 的 14.51.36247.0 x64 DLL 放入临时解压副本，单独运行应用核心。另用临时测试入口把同一份启动器源码的运行库检测指向测试目录，验证了含空格及中文的路径下，从启动器、子进程、识别、翻译到 Qt 显示与 JSON 报告的流程。测试入口和 DLL 均未打包。本次没有在已升级系统运行库的独立 Windows 主机上双击验收。

具备所需系统运行库、SAPI 英语语音和可用音频输出时，在项目根目录执行以下命令可复测。普通版首次准备模型需要联网。

```powershell
pwsh -NoProfile -File .\scripts\TestWindowsLauncher.ps1
.\.venv\Scripts\python.exe scripts\verify_release.py .\dist\releases\v1.1.1\SimulTransOverlay-1.1.1-Windows-x64.zip --cold-start --check-audio
.\.venv\Scripts\python.exe scripts\verify_release.py .\dist\releases\v1.1.1\SimulTransOverlay-1.1.1-Windows-x64-Offline.zip --offline-bundle --check-audio
```

## 1.1.0 历史验收记录

旧版下载附件已撤下，源码和标签保留。以下为当时的本地构建结果和复现命令，当前版本请使用上方说明。

2026-12-22 在 Windows x64、CPython 3.12.16 和 CPU int8 环境验收。桌面默认使用 Whisper tiny 和本地翻译模型。自有代码许可见 [MITNC-1.0](../LICENSE)。

## 离线版增补验收

2026-12-22 在相同 Windows x64 环境，针对带模型的独立离线版进行增量验收。以下记录对应本机构建的 `SimulTransOverlay-1.1.0-Windows-x64-Offline.zip`。普通版的测试分列在下节。

| 检查 | 观察结果 |
| --- | --- |
| 全量回归 | 准备真实模型和英语样本后，109 项通过，无跳过。 |
| 成品解压 | ZIP 470,954,029 字节，展开 719,927,998 字节。437 个文件中包含 21 个识别及翻译模型文件、独立 Silero VAD 资源和第三方声明。全部模型按固定清单校验通过。 |
| 首次使用 | 将成品解压到独立中文路径。空用户目录、无旧配置、未传 `--offline` 或模型路径。EXE 处理 Windows 合成英语音频得到 4 条中文字幕，133 个输入块无丢弃，Qt 离屏显示末句“非常感谢”。 |
| 内置翻译 | EXE 正常加载 4 个方向。另从成品中提取模型，逐一用真实文本验证英译中、中译英、日译英与日译中。日文“今日はいい天気です。”得到“今天天气不错。” |
| 缺失模型与联网 | 在临时解压副本中分别移走识别和翻译权重，两次都明确报告离线错误。各项验收中本地拒绝代理均未捕获 HTTP 连接，用户目录没有生成模型缓存。监听器另用普通版的下载请求做阳性对照。 |
| 硬件 | 单独统计实际系统输出回环，192 kHz 双声道，收到 153600 帧。未识别用户正在播放的内容。 |

在已构建项目根目录执行以下命令复测。验收需要已安装 Windows SAPI 美式英语语音，正常使用离线程序无需该语音包。

```powershell
.\.venv\Scripts\python.exe scripts\verify_release.py .\dist\SimulTransOverlay-1.1.0-Windows-x64-Offline.zip --offline-bundle --check-audio
```

以上测试使用同一台电脑的隔离用户环境。没有对其他物理机器、显卡、托盘和桌面快捷键做兼容性验收。

## 普通版结果

| 检查 | 操作与观察 |
| --- | --- |
| 全量测试 | 设置 `SIMULTRANS_OFFLINE=1` 和 `SIMULTRANS_TEST_WAV` 后，`python -m pytest -q tests` 得到 94 项通过，未跳过。`pip check` 通过。 |
| 首次安装 | 将 ZIP 解压至独立中文路径，使用临时空配置、中文模型缓存和独立工作目录。EXE 的 `--prepare en` 成功下载与校验 tiny 和英中模型。 |
| 离线字幕 | 同一 EXE 以 `--offline --input speech.wav --verify-overlay` 处理 SAPI 合成英语。133 个输入块，0 个丢弃，4 段识别，4 条中文。离屏 Qt 控件实际可见，末条显示“非常感谢”。 |
| 实时处理 | 以 48 kHz 双声道合成语音替代硬件回调的输入，实际执行转单声道、重采样、Silero、识别、翻译及 Qt 主线程渲染。另运行实时入口并点击离屏退出按钮，捕获停止，处理线程退出。 |
| 真实输出设备 | 独立执行 `--check-audio`，实测 WASAPI 默认输出 192000 Hz、双声道，约 0.8 秒收到 153600 帧。仅统计帧数，未将当前播放内容送入识别或保存为文件。 |
| 语言方向 | 使用已缓存的模型做英译中、中译英、日译英和日译中翻译，检查译文关键词。日译中通过英语中转。完整音频样本仅覆盖英译中。 |
| 故障与恢复 | 设备打开失败保留错误提示，断开设备给出提示。空模型目录加离线模式时 EXE 返回 1 并报告缺失文件。校验失败、保存失败、字幕窗口销毁和工作线程退出均有回归测试。 |
| 包内检查 | 运行包含 37 个组件的清单，校验 50 份去重后的许可文件。未包含个人配置、语音样本、日志或 Whisper 与 Argos 权重。 |

合成语音中的 “Today we are going to talk about the weather.” 识别后得到“今天我们要谈谈天气问题。” 此样本用于检查主流程连通性，无法衡量复杂背景音和其他语种下的整体准确率。

## 复现方法

按 [README](../README.md) 安装开发依赖并构建。在项目根目录执行以下命令。需要本机 SAPI 英语语音和可用音频输出，首次下载需要联网。

```powershell
.\.venv\Scripts\python.exe scripts\verify_release.py .\dist\SimulTransOverlay-1.1.0-Windows-x64.zip --cold-start --check-audio
```

脚本创建临时目录并将合成语音直接写入 WAV。只测试缓存模型时可去掉 `--cold-start`，无可用声卡时可以去掉 `--check-audio`。省略相应选项将跳过该项检查。

未验证不同 Windows 机器上的部署、物理桌面的托盘与快捷键、显卡推理和独占全屏覆盖。上述字节数对应开发验收包。正式发布包补充了第三方声明与源码获取说明，下载和 SHA-256 以 [GitHub Releases](https://github.com/luyi14-bits/SimulTransOverlay/releases/tag/v1.1.0) 为准。

---

<details>
<summary>历史归档 · 1.0 旧验收记录，仅供追溯</summary>

# SimulTransOverlay — 终验报告

| 项目 | 内容 |
|------|------|
| **任务编号** | Phase 1-5 全管线验收 |
| **任务名称** | SimulTransOverlay MVP 终验 |
| **验收日期** | 2026-07-03 |
| **测试基准** | 68/68 |
| **验收结论** | ✅ PASS |
| **验收人** | Luyi14-acceptance-testing |

---

## 验收标准

引用 `.trae/specs/simultrans-overlay/checklist.md` 全部 48 条验收项。

---

## 详细验收结果

### Task 1: 项目脚手架 ✅
| 序号 | 验收项 | 状态 | 证据 |
|------|--------|------|------|
| 1.1 | 项目目录结构完整 | ✅ | `src/`, `tests/`, `config/`, `models/`, `docs/` 均已创建 |
| 1.2 | 虚拟环境可创建 | ✅ | `.venv/` 存在，`pip install -r requirements.txt` 可用 |
| 1.3 | config.yaml 可读写 | ✅ | `src/config_loader.py` 可正确加载 YAML |
| 1.4 | .gitignore 含必要区块 | ✅ | Python/IDE/OS/日志 均覆盖 |
| 1.5 | LICENSE MIT | ✅ | 文件存在 |

### Task 2: 音频捕获管线 ✅
| 序号 | 验收项 | 状态 | 证据 |
|------|--------|------|------|
| 2.1 | WASAPI 环回捕获 | ✅ | `src/audio_capture.py` — sounddevice InputStream |
| 2.2 | 重采样 48kHz→16kHz | ✅ | 11 个测试验证 | 
| 2.3 | VAD 断句 | ✅ | 10 个测试验证，静默阈值可配置 |
| 2.4 | test_audio.py 可用 | ✅ | 文件存在 |

### Task 3: ASR 引擎 ✅
| 序号 | 验收项 | 状态 | 证据 |
|------|--------|------|------|
| 3.1 | 工厂模式切换引擎 | ✅ | `create_asr_engine()` 支持 whisper/sensevoice |
| 3.2 | faster-whisper 后端 | ✅ | `src/asr_whisper.py` 含 GPU/CPU 自动检测 |
| 3.3 | SenseVoice 后端 | ✅ | `src/asr_sensevoice.py` |
| 3.4 | 模型管理器 | ✅ | `src/model_manager.py` 含下载/缓存/清理 |
| 3.5 | 转写缓冲 | ✅ | `TranscriptionBuffer` 滑动窗口 5 段 |
| 3.6 | 单元测试 | ✅ | 15 个测试全部通过 |

### Task 4: 翻译引擎 ✅
| 序号 | 验收项 | 状态 | 证据 |
|------|--------|------|------|
| 4.1 | Ollama 客户端 | ✅ | `src/translator.py` — httpx 流式调用 |
| 4.2 | 流式翻译 | ✅ | SSE 逐字回调 |
| 4.3 | 上下文管理 | ✅ | `TranslationContext` 滑动窗口 5 轮 |
| 4.4 | DeepSeek 降级 | ✅ | 工厂函数支持 deepseek 引擎 |
| 4.5 | 单元测试 | ✅ | 11 个测试全部通过 |

### Task 5: 半透明叠加层 ✅
| 序号 | 验收项 | 状态 | 证据 |
|------|--------|------|------|
| 5.1 | 无边框半透明 | ✅ | `FramelessWindowHint` + `WA_TranslucentBackground` |
| 5.2 | 始终置顶 | ✅ | `WindowStaysOnTopHint` |
| 5.3 | 鼠标穿透 | ✅ | `WindowTransparentForInput` |
| 5.4 | 拖拽 + 重置 | ✅ | 支持拖拽定位 |
| 5.5 | 历史字幕滚动 | ✅ | 最多 2 行，半透明缩小上滚 |
| 5.6 | 12 主题 | ✅ | dark/light/glass/blue/green/purple/red/orange/pink/cyber/sunset/ocean |

### Task 6: 控制面板 ✅（部分）
| 序号 | 验收项 | 状态 | 证据 |
|------|--------|------|------|
| 6.2 | 系统托盘 | ✅ | 含显示/隐藏/退出菜单 |
| — | 控制面板 UI | 🟡 | 待后续迭代完善 |

### Task 7: 主管线集成 ✅
| 序号 | 验收项 | 状态 | 证据 |
|------|--------|------|------|
| 7.1 | main.py 启动 | ✅ | `SimulTransPipeline` 串联全链路 |
| 7.2 | 完整流程 | ✅ | Audio→VAD→ASR→Translation→Overlay |
| 7.3 | 日志记录 | ✅ | logging 配置，无 except:pass |
| — | 1 小时稳定性 | 🟡 | 需实际硬件环境验证 |

### Task 8: 打包与发布 ✅
| 序号 | 验收项 | 状态 | 证据 |
|------|--------|------|------|
| 8.1 | build_release.ps1 | ✅ | PyInstaller 打包脚本 |
| 8.2 | README 完整 | ✅ | 含简介/结构/架构/使用说明 |
| 8.3 | PIPELINE_KANBAN | ✅ | 管线看板已创建 |
| 8.4 | 标准文件齐全 | ✅ | CONTRIBUTING/CODE_OF_CONDUCT/SECURITY/CHANGELOG |

---

## 测试统计

| 模块 | 测试数 | 通过 | 状态 |
|------|--------|------|------|
| 音频捕获 | 9 | 9 | ✅ |
| 音频重采样 | 11 | 11 | ✅ |
| VAD | 10 | 10 | ✅ |
| ASR 引擎 | 15 | 15 | ✅ |
| 翻译引擎 | 11 | 11 | ✅ |
| 叠加层 | 14 | 14 | ✅ |
| **总计** | **68** | **68** | **✅ 100%** |

---

## 代码质量评价

| 维度 | 评分 | 说明 |
|------|------|------|
| 模块分层 | ⭐⭐⭐⭐ | audio/VAD/ASR/translation/overlay 职责清晰分离 |
| 职责分离 | ⭐⭐⭐⭐ | 每个模块单一职责，通过工厂模式解耦 |
| 导出规范 | ⭐⭐⭐⭐⭐ | `__init__.py` 全量导出公开 API |
| 配置管理 | ⭐⭐⭐⭐ | YAML + 配置加载器 + 默认值 |
| 异常处理 | ⭐⭐⭐⭐ | 所有 except 有日志，无静默吞异常 |
| 类型安全 | ⭐⭐⭐⭐ | 全部函数有 type hint |
| 测试覆盖 | ⭐⭐⭐⭐ | 68 个测试，覆盖所有模块 |
| API 兼容性 | ⭐⭐⭐⭐ | 多引擎降级（Whisper/SenseVoice、Ollama/DeepSeek） |

---

## 问题与改进建议

| 严重度 | 问题 | 文件 | 建议 |
|--------|------|------|------|
| 🟡 轻微 | DeepSeek API Key 明文配置 | `config/config.yaml` | 建议用户通过环境变量注入 |
| 🟡 轻微 | 控制面板 UI 未实现 | — | 下一迭代实现 5 Tab 控制面板 |
| 🔵 建议 | 全局快捷键 | — | 后续添加 Ctrl+Shift+T 显示/隐藏 |
| 🔵 建议 | 首次启动引导向导 | — | 后续添加模型下载引导 |

---

## 验收结论

**✅ 综合评分：4.5/5 — MVP PASS**

SimulTransOverlay MVP 已完成全部 5 个 Phase 的核心功能：
- ✅ 系统音频捕获 → VAD → ASR → 翻译 → 半透明叠加层全链路
- ✅ 68 个自动化测试全部通过
- ✅ 12 个半透明主题
- ✅ 本地离线运行，隐私安全
- ✅ 标准文件齐全，可进入发布阶段

**建议**：在安装 Ollama + 下载 ASR 模型后，运行 `python main.py` 即可使用。

</details>
