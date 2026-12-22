import json

import pytest
import yaml

import main
from src import config_loader as settings


def test_defaults_are_independent_and_need_no_files(tmp_path, monkeypatch):
    missing = tmp_path / "config.yaml"
    monkeypatch.setattr(settings, "DEFAULT_CONFIG_PATH", missing)
    monkeypatch.setattr(settings.sys, "frozen", True, raising=False)
    first = settings.load_config()
    first["asr"]["model"] = "medium"
    assert settings.load_config()["asr"]["model"] == "tiny"
    assert not missing.exists()


def test_roundtrip_excludes_legacy_credentials(tmp_path):
    path = tmp_path / "配置" / "config.yaml"
    config = {"audio": {"device_name": "耳机"}, "overlay": {"font_size": 26, "token": "secret"},
              "translation": {"engine": "deepseek", "api_key": "secret", "target_language": "zh-CN"}}
    settings.save_config(config, path)
    assert "secret" not in path.read_text("utf8")
    got = settings.load_config(path)
    assert got["audio"]["device_name"] == "耳机" and got["overlay"]["font_size"] == 26
    assert got["translation"] == {"engine": "builtin", "target_language": "zh"}


def test_failed_save_does_not_destroy_profile(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_text("{}", encoding="utf8")

    def denied(*args):
        raise PermissionError("denied")

    monkeypatch.setattr(settings.os, "replace", denied)
    with pytest.raises(PermissionError):
        settings.save_config(settings.DEFAULTS, path)
    assert path.read_text("utf8") == "{}"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("data", [
    ["not a mapping"], {"asr": None}, {"asr": {"model": "../tmp"}},
    {"overlay": {"history_lines": -1}}, {"vad": {"silence_threshold": True}},
    {"translation": {"target_language": "fr"}},
])
def test_invalid_setting_is_reported(data, tmp_path):
    path = tmp_path / "invalid.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf8")
    with pytest.raises(ValueError):
        settings.load_config(path)


def test_diagnostic_error_has_nonzero_exit_code(tmp_path):
    report = tmp_path / "result.json"
    assert main.main(["--input", str(tmp_path / "missing.wav"), "--report", str(report)]) == 1
    assert json.loads(report.read_text("utf8"))["ok"] is False
