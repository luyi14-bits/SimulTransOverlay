"""Exercise the frozen entry hook, settings isolation, model lookup, and ZIP guard."""
import os
from pathlib import Path
import runpy
import sys
from zipfile import ZipFile

import pytest

from scripts.package_release import package
from src import config_loader, model_manager, translation_models


@pytest.fixture
def offline(tmp_path, monkeypatch):
    # Replace the mapping itself so the runtime hook cannot leak flags to other tests.
    monkeypatch.setattr(os, "environ", dict(os.environ, LOCALAPPDATA=str(tmp_path / "用户目录"),
                                            SIMULTRANS_OFFLINE="0", SIMULTRANS_MODEL_DIR="old-cache"))
    monkeypatch.setattr(sys, "executable", str(tmp_path / "解压测试" / "_internal" / "SimulTransOverlay.exe"))
    monkeypatch.setattr(sys, "_simultrans_offline_bundle", False, raising=False)
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/offline_runtime.py"))
    return tmp_path / "解压测试" / "models"


def test_bundled_paths_override_foreign_settings(offline):
    assert model_manager.model_root() == offline
    assert translation_models.model_dir() == offline / "translation"
    assert model_manager.data_dir().name == "SimulTransOverlay-Offline"
    assert os.environ["SIMULTRANS_OFFLINE"] == os.environ["HF_HUB_OFFLINE"] == "1"
    assert os.environ["HF_HUB_DISABLE_TELEMETRY"] == "1"


def test_offline_models_are_read_only_and_never_fetched(offline, monkeypatch):
    monkeypatch.setattr(model_manager.requests, "get", lambda *a, **kw: pytest.fail("network"))
    manager = model_manager.ModelManager()
    with pytest.raises(RuntimeError, match="离线版"):
        manager.download("tiny")
    with pytest.raises(RuntimeError, match="离线版"):
        manager.clear_cache()
    with pytest.raises(translation_models.TranslationModelError, match="离线版"):
        translation_models.prepare_model(translation_models.PACKAGES["en", "zh"])
    assert not offline.exists()


def test_offline_ui_only_offers_bundled_model(offline, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from src import audio_capture
    from src.control_panel import ControlPanel
    monkeypatch.setattr(audio_capture, "list_loopback_devices", lambda: [])
    app = QApplication.instance() or QApplication([])
    panel = ControlPanel(config_loader.DEFAULTS, config_path=tmp_path / "profile.yaml")
    try:
        assert panel.model_combo.count() == 1 and not panel.model_combo.isEnabled()
        assert panel.get_settings()["asr"]["model"] == "tiny"
        with pytest.raises(ValueError, match="tiny"):
            config_loader.save_config({"asr": {"model": "base"}}, tmp_path / "invalid.yaml")
    finally:
        panel.close()
        app.processEvents()


def test_standard_archive_still_excludes_weights(tmp_path):
    folder = tmp_path / "SimulTransOverlay"
    folder.mkdir()
    for name in ("LICENSE", "README.md", "THIRD-PARTY-LICENSES.md", "SimulTransOverlay.exe"):
        (folder / name).write_bytes(b"fixture")
    for name in ("_internal", "third-party"):
        (folder / name).mkdir()
    archive = package(folder, "1.1.0")
    with ZipFile(archive) as z:
        assert "SimulTransOverlay/SimulTransOverlay.exe" in z.namelist()
    (folder / "_internal" / "model.bin").write_bytes(b"fixture")
    with pytest.raises(RuntimeError, match="model.bin"):
        package(folder, "1.1.0")
    with ZipFile(archive) as z:
        assert not any(name.endswith("model.bin") for name in z.namelist())
