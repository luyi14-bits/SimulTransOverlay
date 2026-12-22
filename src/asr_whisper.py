"""Local Whisper inference, with CPU fallback for incomplete CUDA installations."""
import logging
import os

import numpy as np

from .asr_engine import BaseASREngine
from .model_manager import ModelManager

logger = logging.getLogger(__name__)


class WhisperASREngine(BaseASREngine):
    def __init__(self, model_size="tiny", language="auto", device="cpu", compute_type="int8"):
        super().__init__(language=language)
        self.name = "faster-whisper"
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model = None
        self.detected_language = None
        self.active_device = None
        self._path = None

    def _resolve_device(self):
        import ctranslate2
        device = self.device
        if device == "auto":
            try:
                device = "cuda" if ctranslate2.get_cuda_device_count() else "cpu"
            except RuntimeError:
                device = "cpu"
        compute = self.compute_type
        if not compute or compute == "auto":
            compute = "int8" if device == "cpu" else "float16"
        if device == "cpu" and "float16" in compute:
            compute = "int8"
        return device, compute

    def _open(self, device, compute):
        from faster_whisper import WhisperModel
        self._model = WhisperModel(
            str(self._path), device=device, compute_type=compute,
            cpu_threads=min(4, os.cpu_count() or 1), local_files_only=True,
        )
        self.active_device = device
        self.is_loaded = True

    def load_model(self, progress_callback=None):
        if self.is_loaded:
            return
        manager = ModelManager()
        manager.download(self.model_size, progress_callback)
        self._path = manager.get_model_path(self.model_size)
        device, compute = self._resolve_device()
        try:
            self._open(device, compute)
        except (ValueError, RuntimeError, OSError):
            if device != "cuda":
                raise
            logger.warning("CUDA initialization failed, using CPU int8")
            self._open("cpu", "int8")

    def _infer(self, audio):
        segments, info = self._model.transcribe(
            audio, language=None if self.language == "auto" else self.language,
            beam_size=3, vad_filter=False, condition_on_previous_text=False,
        )
        text = "".join(s.text for s in segments).strip()
        self.detected_language = info.language
        return text

    def transcribe(self, audio):
        if not self.is_loaded:
            raise RuntimeError("Model not loaded. Call load_model() first.")
        self.detected_language = None
        if not audio.size:
            return ""
        if audio.ndim != 1 or audio.dtype != np.float32:
            raise ValueError("Expected mono float32 audio at 16 kHz")
        try:
            return self._infer(audio)
        except (RuntimeError, OSError):
            if self.active_device != "cuda":
                raise
            # CUDA may fail on the first iteration over the lazy segment generator.
            logger.warning("CUDA inference failed, retrying locally on CPU")
            self.unload()
            self._open("cpu", "int8")
            return self._infer(audio)

    def unload(self):
        self._model = None
        self.is_loaded = False
        self.active_device = None
