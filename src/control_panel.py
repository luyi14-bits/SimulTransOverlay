"""Edit a copy of the active profile. Only a successful save applies changes."""
import copy
import json
import platform
import zipfile

from PySide6 import __version__ as qt_version
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from . import __version__, is_offline_bundle
from .subtitle_overlay import THEMES

_MODELS = ("tiny", "base", "small", "medium")
_LANGUAGES = {"auto": "自动识别", "ja": "日语", "en": "英语", "zh": "中文"}
_DEVICES = {"cpu": "CPU", "auto": "自动选择", "cuda": "NVIDIA CUDA"}
_THEME_LABELS = {
    "dark": "夜幕", "light": "白昼", "glass": "雾灰", "blue": "冷蓝", "green": "薄荷",
    "purple": "鸢尾", "red": "珊瑚", "orange": "琥珀", "pink": "樱粉",
    "cyber": "荧光", "sunset": "落日", "ocean": "深海",
}
_STYLE = """
QDialog, QTabWidget::pane { background: #f4f7f7; border: 0; }
QWidget { color: #183236; font-family: "Microsoft YaHei UI"; font-size: 14px; }
QLabel#heading { color: #12383b; font-weight: 600; font-size: 23px; }
QLabel#hint { color: #45656a; font-size: 13px; }
QLabel#feedback { color: #a13321; font-size: 13px; }
QTabBar::tab { padding: 9px 14px; color: #426267; border-bottom: 2px solid #d9e5e5; }
QTabBar::tab:selected { color: #006956; border-bottom: 2px solid #007762; font-weight: 600; }
QTabBar::tab:hover { background: #e5efed; }
QComboBox, QSpinBox, QPushButton { background: #ffffff; border: 1px solid #b4c9c8;
    border-radius: 5px; min-height: 25px; padding: 4px 10px; }
QComboBox:focus, QSpinBox:focus, QPushButton:focus { border: 2px solid #008970; }
QComboBox QAbstractItemView { background: white; selection-background-color: #006856;
    selection-color: white; }
QPushButton:hover { background: #e4efed; }
QPushButton#save { color: white; background: #006f5d; border: 1px solid #006f5d; }
QPushButton#save:hover { background: #005748; }
QPushButton#save:focus { border: 2px solid #073837; }
QSlider::groove:horizontal { height: 5px; background: #bdd1d0; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #00876d; }
QSlider::handle:horizontal { background: #006856; width: 16px; margin: -6px 0; border-radius: 8px; }
"""


def _note(text):
    label = QLabel(text)
    label.setObjectName("hint")
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _combo(items, current):
    combo = QComboBox()
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    for key, name in items.items():
        combo.addItem(name, key)
    if current and combo.findData(current) == -1:
        # Preserve existing custom model paths and disconnected devices.
        combo.addItem(str(current), current)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


class ControlPanel(QDialog):
    config_saved = Signal(dict)

    def __init__(self, config=None, parent=None, *, config_path=None):
        super().__init__(parent)
        self._config = copy.deepcopy(config or {})
        self._config_path = config_path
        self.setWindowTitle("SimulTransOverlay · 设置")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(520, 420)
        self.resize(550, 450)
        self.setStyleSheet(_STYLE)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(14)
        heading = QLabel("同传设置")
        heading.setObjectName("heading")
        outer.addWidget(heading)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        self.error_label = _note("")
        self.error_label.setObjectName("feedback")
        self.error_label.hide()
        self._audio()
        self._speech()
        self._translation()
        self._appearance()
        self._about()
        outer.addWidget(self.error_label)
        outer.addWidget(_note("保存后立即更新字幕外观。音频、识别和翻译设置在下次启动时生效。"))
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        self.save_button = QPushButton("保存设置")
        self.save_button.setObjectName("save")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)
        outer.addLayout(buttons)

    def _page(self, title):
        tab = QWidget()
        form = QFormLayout(tab)
        form.setContentsMargins(2, 19, 2, 3)
        form.setHorizontalSpacing(22)
        form.setVerticalSpacing(12)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.tabs.addTab(tab, title)
        return form

    def _audio(self):
        from .audio_capture import list_loopback_devices

        form = self._page("音频")
        names = {"auto": "跟随系统默认输出"}
        try:
            for dev in list_loopback_devices():
                names[dev["name"]] = dev["name"]
        except Exception:
            self._feedback("读取音频设备失败。请检查设备连接，关闭设置后再试。")
        current = self._config.get("audio", {}).get("device_name") or "auto"
        if current not in names:
            names[current] = f"{current}（未连接）"
        self.device_combo = _combo(names, current)
        form.addRow("播放设备", self.device_combo)
        form.addRow(_note("选择视频实际使用的扬声器或耳机。应用通过音频回环获取播放内容，不会打开麦克风。"))
        if len(names) == 1:
            form.addRow(_note("未找到可用的输出设备。连接扬声器或耳机后重新打开设置。"))

    def _speech(self):
        form = self._page("语音识别")
        asr = self._config.get("asr", {})
        self.lang_combo = _combo(_LANGUAGES, asr.get("language", "auto"))
        if is_offline_bundle():
            self.model_combo = _combo({"tiny": "tiny（已内置）"}, "tiny")
            self.model_combo.setEnabled(False)
        else:
            self.model_combo = _combo({m: m for m in _MODELS}, asr.get("model", "tiny"))
        self.device_type_combo = _combo(_DEVICES, asr.get("device", "cpu"))
        form.addRow("原声语言", self.lang_combo)
        form.addRow("Whisper 模型", self.model_combo)
        form.addRow("计算设备", self.device_type_combo)
        if is_offline_bundle():
            form.addRow(_note("离线版已内置识别和翻译模型，无需联网。原声语种固定时，可手动指定以减少误判。"))
        else:
            form.addRow(_note("语种固定时可直接指定原声语言。初次使用建议选择 tiny 和 CPU，较大的模型需要更多内存。"))

    def _translation(self):
        form = self._page("翻译")
        target = self._config.get("translation", {}).get("target_language", "zh")
        if target.lower() in ("zh-cn", "zh-tw"):
            target = "zh"
        self.tgt_lang_combo = _combo({"zh": "中文", "en": "英语"}, target)
        form.addRow("字幕语言", self.tgt_lang_combo)
        form.addRow(_note("使用本地翻译模型。支持中英互译、日译中和日译英。原声与字幕语言相同时直接显示识别结果。"))

    def _appearance(self):
        form = self._page("字幕")
        settings = self._config.get("overlay", {})
        self.theme_combo = _combo({k: _THEME_LABELS.get(k, k) for k in THEMES},
                                  settings.get("theme", "dark"))
        self.font_spin = QSpinBox()
        self.font_spin.setRange(12, 72)
        self.font_spin.setValue(settings.get("font_size", 24))
        self.font_spin.setSuffix(" px")
        opacity = QHBoxLayout()
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(10, 100)
        percent = QLabel()
        self.opacity_slider.valueChanged.connect(lambda value: percent.setText(f"{value}%"))
        self.opacity_slider.setValue(round(settings.get("background_opacity", 0.5) * 100))
        percent.setText(f"{self.opacity_slider.value()}%")
        opacity.addWidget(self.opacity_slider)
        opacity.addWidget(percent)
        self.history_spin = QSpinBox()
        self.history_spin.setRange(0, 5)
        self.history_spin.setSpecialValueText("只显示当前字幕")
        self.history_spin.setValue(settings.get("history_lines", 2))
        form.addRow("配色", self.theme_combo)
        form.addRow("字号", self.font_spin)
        form.addRow("背景不透明度", opacity)
        form.addRow("保留历史条数", self.history_spin)

    def _about(self):
        form = self._page("关于")
        edition = " 离线版" if is_offline_bundle() else ""
        form.addRow(QLabel(f"SimulTransOverlay{edition}   {__version__}   ·   MITNC-1.0"))
        form.addRow(_note("拖动字幕上方的手柄可移动窗口。Windows 快捷键可用时，Ctrl + Shift + T 显示或隐藏字幕，Ctrl + Shift + Q 退出。"))
        diagnostics = QPushButton("导出诊断信息")
        diagnostics.clicked.connect(self._export_diagnostics)
        form.addRow(diagnostics)
        form.addRow(_note("仅包含软件版本、模型选项与语言设置，不包含日志、字幕、音频、设备名和密钥。"))

    def get_settings(self):
        updated = copy.deepcopy(self._config)
        updated.setdefault("audio", {})["device_name"] = self.device_combo.currentData()
        updated.setdefault("asr", {}).update(
            engine="faster-whisper", model=self.model_combo.currentData(),
            language=self.lang_combo.currentData(), device=self.device_type_combo.currentData(),
        )
        updated["asr"].setdefault("compute_type", "int8")
        updated.setdefault("translation", {}).update(
            engine="builtin", target_language=self.tgt_lang_combo.currentData(),
        )
        updated.setdefault("overlay", {}).update(
            theme=self.theme_combo.currentData(), font_size=self.font_spin.value(),
            background_opacity=self.opacity_slider.value() / 100,
            history_lines=self.history_spin.value(),
        )
        return updated

    def _feedback(self, message):
        self.error_label.setText(message)
        self.error_label.show()

    def _save(self):
        from .config_loader import save_config
        config = self.get_settings()
        try:
            save_config(config, self._config_path)
        except (ValueError, OSError) as exc:
            self._feedback(f"无法保存设置，请检查配置和目录权限。{exc}")
            return
        self.config_saved.emit(config)
        self.accept()

    def write_diagnostics(self, path):
        """Export only enumerated settings. Never include arbitrary YAML or logs."""
        def known(combo, allowed):
            value = combo.currentData()
            return value if value in allowed else "custom"

        report = {
            "version": __version__, "python": platform.python_version(), "pyside": qt_version,
            "asr": {"language": known(self.lang_combo, _LANGUAGES),
                    "model": known(self.model_combo, _MODELS),
                    "device": known(self.device_type_combo, _DEVICES)},
            "target": known(self.tgt_lang_combo, ("zh", "en")),
        }
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("diagnostics.json", json.dumps(report, indent=2))

    def _export_diagnostics(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "保存诊断文件", "diagnostics.zip", "ZIP (*.zip)"
        )
        if path:
            try:
                self.write_diagnostics(path)
            except OSError as exc:
                self._feedback(f"无法导出诊断文件。{exc}")
            else:
                self._feedback("诊断信息已导出。")
