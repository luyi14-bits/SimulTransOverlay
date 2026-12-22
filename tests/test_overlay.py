"""Exercise real offscreen Qt widgets without registering system shortcuts."""
import copy
import json
import os
import threading
import weakref
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from src import audio_capture
from src.control_panel import ControlPanel
from src.subtitle_overlay import OverlayApp, SubtitleOverlay, THEMES


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    assert instance.platformName() == "offscreen"
    return instance


@pytest.fixture
def overlay(app):
    window = SubtitleOverlay()
    yield window
    window.close()
    app.processEvents()


@pytest.fixture
def config():
    return {
        "audio": {"device_name": "Headphones", "blocksize": 1536},
        "asr": {"model": "base", "language": "ja", "device": "cpu", "compute_type": "int8"},
        "vad": {"silence_threshold": 0.4},
        "translation": {"engine": "builtin", "target_language": "en"},
        "overlay": {"theme": "ocean", "font_size": 20, "background_opacity": 0.75,
                    "history_lines": 1},
        "extra": {"key": "preserve me"},
    }


def test_initial_window_and_toolbar_lifecycle(overlay, app):
    assert (overlay.window_width, overlay.window_height) == (600, 100)
    assert overlay.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert overlay.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert not overlay.toolbar.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert not overlay.toolbar.isVisible()
    overlay.show()
    app.processEvents()
    assert overlay.isVisible() and overlay.toolbar.isVisible()
    assert overlay.status_label.text()
    overlay.toggle_visibility()
    assert not overlay.isVisible() and not overlay.toolbar.isVisible()
    overlay.toggle_visibility()
    assert overlay.isVisible() and overlay.toolbar.isVisible()
    overlay.close()
    assert not overlay.toolbar.isVisible()


def test_closing_overlay_releases_toolbar_without_waiting_for_cyclic_gc(app):
    window = SubtitleOverlay()
    window.show()
    app.processEvents()
    owner = weakref.ref(window)
    toolbar = weakref.ref(window.toolbar)
    window.close()
    del window
    # Collection on a later VAD / ASR worker would destroy Qt windows off-thread.
    assert owner() is None and toolbar() is None


def test_worker_dispatch_is_queued_and_rich_text_is_never_interpreted(overlay, app):
    payload = '<img src="https://invalid.example">你好'
    worker = threading.Thread(target=lambda: overlay.show_text(payload))
    worker.start()
    worker.join(2)
    assert not worker.is_alive()
    assert not overlay.current_label.text()
    app.processEvents()
    assert overlay.current_label.text() == payload
    assert overlay.current_label.textFormat() == Qt.TextFormat.PlainText
    assert overlay.status_label.isHidden()


def test_status_updates_do_not_enter_history(overlay, app):
    overlay.show()
    overlay.show_text("first")
    worker = threading.Thread(target=lambda: overlay.show_status("正在加载模型"))
    worker.start()
    worker.join(2)
    app.processEvents()
    assert overlay.status_label.isVisible()
    assert overlay.status_label.text() == "正在加载模型"
    overlay.show_text("second")
    assert overlay.history == ["first"]
    assert overlay.status_label.isHidden()


def test_wrapped_subtitle_is_not_clipped_by_history(overlay, app):
    overlay.show()
    for text in ("第一句", "短句", "This is a long subtitle with several words. " * 3):
        overlay.show_text(text)
    app.processEvents()
    label = overlay.current_label
    assert label.height() >= label.heightForWidth(label.width())
    assert overlay.toolbar.y() + overlay.toolbar.height() < overlay.y()


def test_rolling_history_and_live_settings(overlay):
    for text in ("1", "2", "", "3", "4"):
        overlay.show_text(text)
    assert overlay.history == ["2", "3"]
    assert overlay.history_layout.count() == 2
    overlay.apply_settings({"history_lines": 0, "theme": "ocean", "font_size": 34,
                            "background_opacity": 0.6})
    assert overlay.history == [] and overlay.history_layout.count() == 0
    assert overlay.font_size == 34 and overlay.theme == "ocean"
    assert overlay.opacity == 0.6
    overlay.show_text("5")
    assert overlay.history == []
    assert overlay.current_label.text() == "5"


def test_themes_keep_text_opaque_and_background_valid(overlay):
    assert len(THEMES) >= 10
    for name in THEMES:
        overlay.set_theme(name)
        assert overlay.theme == name
        assert overlay.centralWidget()._bg_color.isValid()
    overlay.set_theme("not-a-theme")
    assert overlay.theme == "dark"
    overlay.set_opacity_value(0.02)
    assert overlay.opacity == 0.1 and overlay.windowOpacity() == 1
    overlay.set_opacity_value(1.2)
    assert overlay.opacity == 1


def test_main_thread_required_for_overlay_controller(app):
    errors = []

    def attempt():
        try:
            OverlayApp()
        except RuntimeError as exc:
            errors.append(str(exc))

    worker = threading.Thread(target=attempt)
    worker.start()
    worker.join(2)
    assert errors and "main" in errors[0].lower()


def test_save_uses_selected_config_and_applies_appearance(app, tmp_path, config, monkeypatch):
    import yaml

    monkeypatch.setattr(audio_capture, "list_loopback_devices",
                        lambda: [{"index": 17, "name": "Headphones"}])
    original = copy.deepcopy(config)
    path = tmp_path / "profile.yaml"
    controller = OverlayApp(config=config, config_path=path)
    try:
        assert controller.tray is None
        assert not controller.hotkeys
        controller.overlay.show()
        controller.overlay.toolbar.settings_button.click()
        app.processEvents()
        panel = controller.panel
        assert panel.isVisible()
        assert panel.device_combo.currentData() == "Headphones"
        assert panel.tgt_lang_combo.currentData() == "en"
        assert panel.lang_combo.currentData() == "ja"
        panel.font_spin.setValue(32)
        panel.theme_combo.setCurrentIndex(panel.theme_combo.findData("blue"))
        panel.device_combo.setCurrentIndex(0)
        panel.save_button.click()
        app.processEvents()
        assert path.exists()
        written = yaml.safe_load(path.read_text("utf8"))
        assert written["audio"]["device_name"] == "auto"
        assert written["asr"]["language"] == "ja"
        assert written["translation"]["target_language"] == "en"
        assert written["overlay"]["theme"] == "blue"
        assert written["vad"] == original["vad"]
        # The shared writer discards unknown sections to keep obsolete API keys out.
        assert "extra" not in written
        assert written["overlay"]["history_lines"] == 1
        assert written["overlay"]["background_opacity"] == 0.75
        assert controller.overlay.font_size == 32 and controller.overlay.theme == "blue"
        assert controller.panel is None
    finally:
        controller.close()


def test_device_disconnected_and_cancel_preserve_config(app, tmp_path, config, monkeypatch):
    monkeypatch.setattr(audio_capture, "list_loopback_devices", lambda: [])
    path = tmp_path / "untouched.yaml"
    panel = ControlPanel(config, config_path=path)
    assert panel.get_settings()["audio"]["device_name"] == "Headphones"
    panel.font_spin.setValue(33)
    panel.reject()
    assert not path.exists()
    assert config["overlay"]["font_size"] == 20


def test_failed_save_stays_editable(app, tmp_path, config, monkeypatch):
    monkeypatch.setattr(audio_capture, "list_loopback_devices", lambda: [])
    panel = ControlPanel(config, config_path=tmp_path)
    panel.show()
    panel.save_button.click()
    assert panel.isVisible() and panel.error_label.text()
    panel.reject()


def test_safe_diagnostics_excludes_secrets_paths_and_transcript(app, tmp_path, config, monkeypatch):
    monkeypatch.setattr(audio_capture, "list_loopback_devices", lambda: [])
    config["translation"]["deepseek"] = {"api_key": "secret-material"}
    config["asr"]["model"] = "C:/private/model-dir"
    config["secret"] = "hidden transcript"
    panel = ControlPanel(config)
    path = tmp_path / "safe.zip"
    panel.write_diagnostics(path)
    with zipfile.ZipFile(path) as bundle:
        assert bundle.namelist() == ["diagnostics.json"]
        data = bundle.read("diagnostics.json").decode()
        assert json.loads(data)["asr"]["language"] == "ja"
        for term in ("Headphones", "secret-material", "hidden transcript", "private"):
            assert term not in data
    panel.reject()
