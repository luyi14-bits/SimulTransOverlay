"""Writable per-user settings. A fresh clone needs no local configuration."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile

import yaml

from . import is_offline_bundle
from .model_manager import data_dir


DEFAULT_CONFIG_PATH = data_dir() / "config.yaml"
DEFAULTS = {
    "audio": {"device_name": "auto"},
    "vad": {"silence_threshold": 0.5},
    "asr": {"engine": "faster-whisper", "model": "tiny", "language": "auto",
            "device": "cpu", "compute_type": "int8"},
    "translation": {"engine": "builtin", "target_language": "zh"},
    "overlay": {"theme": "dark", "font_size": 24, "font_color": "#FFFFFF",
                "background_color": "#000000", "background_opacity": 0.65,
                "history_lines": 2, "window_width": 760, "window_height": 155},
}


def _normalize(data):
    if not isinstance(data, dict):
        raise ValueError("设置必须是 YAML 映射")
    config = deepcopy(DEFAULTS)
    for section, defaults in config.items():
        user = data.get(section, {})
        if not isinstance(user, dict):
            raise ValueError(f"无效设置项 {section}")
        # Do not carry credentials or legacy cloud-provider keys into a new file.
        defaults.update({key: user[key] for key in defaults.keys() & user.keys()})
    device_name = config["audio"]["device_name"]
    if device_name is None or device_name == "":
        config["audio"]["device_name"] = "auto"
    elif not isinstance(device_name, str):
        raise ValueError("播放设备应为设备名称或 auto")
    asr = config["asr"]
    if asr["engine"] != "faster-whisper":
        raise ValueError("桌面版语音识别引擎请选择 faster-whisper")
    if asr["compute_type"] not in ("auto", "float16", "int8", "float32", "int8_float16", "int8_float32"):
        raise ValueError("无法识别语音模型精度设置")
    if asr["model"] not in ("tiny", "base", "small", "medium"):
        raise ValueError("语音模型请选择 tiny、base、small 或 medium")
    if is_offline_bundle() and asr["model"] != "tiny":
        raise ValueError("离线版仅内置 tiny 识别模型，请将配置中的 asr.model 设置为 tiny")
    if asr["device"] not in ("auto", "cpu", "cuda"):
        raise ValueError("设备请选择 auto、cpu 或 cuda")
    if asr["language"] not in ("auto", "zh", "en", "ja"):
        raise ValueError("源语言请选择 auto、zh、en 或 ja")
    translation = config["translation"]
    translation["engine"] = "builtin"
    target = translation["target_language"]
    if isinstance(target, str) and target.lower() in ("zh-cn", "zh-tw"):
        translation["target_language"] = "zh"
    if translation["target_language"] not in ("en", "zh"):
        raise ValueError("目标语言请选择 zh 或 en")
    threshold = config["vad"]["silence_threshold"]
    if type(threshold) not in (int, float) or not 0 < threshold <= 30:
        raise ValueError("停顿分段时长应大于 0 秒，最多 30 秒")
    overlay = config["overlay"]
    for key, low, high in (("font_size", 12, 72), ("history_lines", 0, 5),
                           ("window_width", 240, 7680), ("window_height", 60, 2160)):
        if type(overlay[key]) is not int or not low <= overlay[key] <= high:
            raise ValueError(f"字幕设置 {key} 需要 {low} 到 {high} 的整数")
    opacity = overlay["background_opacity"]
    if type(opacity) not in (int, float) or not 0.1 <= opacity <= 1:
        raise ValueError("字幕透明度应在 0.1 到 1 之间")
    if not isinstance(overlay["theme"], str):
        raise ValueError("字幕主题应为名称")
    return config


def load_config(config_path=None):
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    if config_path is None and not path.exists():
        legacy = Path(__file__).resolve().parents[1] / "config" / "config.yaml"
        if getattr(sys, "frozen", False) or not legacy.is_file():
            return deepcopy(DEFAULTS)
        path = legacy
    parsed = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    return _normalize({} if parsed is None else parsed)


def save_config(config, config_path=None):
    data = _normalize(config)
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf8", dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            yaml.safe_dump(data, out, allow_unicode=True, sort_keys=False)
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)
    return path


def get_audio_config(config):
    return {**DEFAULTS["audio"], **config.get("audio", {})}


def get_vad_config(config):
    return {**DEFAULTS["vad"], **config.get("vad", {})}


def get_asr_config(config):
    return {**DEFAULTS["asr"], **config.get("asr", {})}


def get_translation_config(config):
    return {**DEFAULTS["translation"], **config.get("translation", {})}


def get_overlay_config(config):
    return {**DEFAULTS["overlay"], **config.get("overlay", {})}
