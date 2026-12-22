"""SimulTransOverlay. Keep headless imports independent of GUI and audio drivers."""
from importlib import import_module
import os
from pathlib import Path
import sys


def _load_cpp_runtime():
    # Some Windows installations have a system msvcp140 older than the wheels
    # require. Pin the trusted Qt runtime before loading any native ML modules.
    if sys.platform != "win32":
        return None
    import ctypes
    if getattr(sys, "frozen", False):
        base = Path(sys._MEIPASS)
        candidates = [base / "msvcp140.dll", base / "PySide6" / "msvcp140.dll"]
    else:
        import sysconfig
        candidates = [Path(sysconfig.get_paths()["purelib"]) / "PySide6" / "msvcp140.dll"]
    for file in candidates:
        if file.is_file():
            return ctypes.WinDLL(os.fspath(file))
    return None


_CPP_RUNTIME = _load_cpp_runtime()


def is_offline_bundle() -> bool:
    """Distinguish the standalone build from a standard run with --offline."""
    return getattr(sys, "_simultrans_offline_bundle", False)


__version__ = "1.1.0"

_GROUPS = {
    "audio_capture": "AudioCapture list_loopback_devices find_device_by_name",
    "resample": "StreamingResampler resample_to_16khz validate_audio_format",
    "vad_processor": "SileroVADProcessor",
    "asr_engine": "BaseASREngine TranscriptionBuffer create_asr_engine",
    "asr_whisper": "WhisperASREngine",
    "asr_sensevoice": "SenseVoiceASREngine",
    "model_manager": "ModelManager",
    "config_loader": "load_config save_config get_audio_config get_vad_config get_asr_config get_translation_config get_overlay_config",
    "translator": "BuiltinTranslator TranslationContext create_translator _resolve_lang",
    "subtitle_overlay": "SubtitleOverlay OverlayApp THEMES TranslucentWidget",
    "control_panel": "ControlPanel",
    "pipeline": "PipelineWorker PipelineMetrics BackpressureStrategy MemoryMonitor ModelLifecycleManager",
}
_EXPORTS = {symbol: module for module, names in _GROUPS.items() for symbol in names.split()}
__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    value = getattr(import_module(f".{_EXPORTS[name]}", __name__), name)
    globals()[name] = value
    return value
