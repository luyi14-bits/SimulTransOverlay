"""Exercise the real factory, recognizer adapter, and on-disk verification."""
import hashlib
from types import SimpleNamespace

import numpy as np
import pytest

from src.asr_engine import create_asr_engine, TranscriptionBuffer
from src.asr_whisper import WhisperASREngine
from src import model_manager as models


def test_factory():
    engine = create_asr_engine()
    assert isinstance(engine, WhisperASREngine)
    assert (engine.model_size, engine.language, engine.device, engine.compute_type) == (
        "tiny", "auto", "cpu", "int8")
    assert create_asr_engine("sensevoice").name == "sensevoice"
    with pytest.raises(ValueError, match="Unknown engine"):
        create_asr_engine("invalid")


def test_recognizer_consumes_segments_and_detected_language():
    class Decoder:
        def transcribe(self, audio, **options):
            assert options["language"] is None and not options["vad_filter"]
            segments = (SimpleNamespace(text=part) for part in [" Hello", " world!"])
            return segments, SimpleNamespace(language="en")

    engine = create_asr_engine()
    audio = np.zeros(16000, dtype=np.float32)
    with pytest.raises(RuntimeError, match="not loaded"):
        engine.transcribe(audio)
    engine._model = Decoder()
    engine.is_loaded = True
    assert engine.transcribe(audio) == "Hello world!"
    assert engine.detected_language == "en"
    assert engine.transcribe(audio[:0]) == "" and engine.detected_language is None
    with pytest.raises(ValueError, match="mono"):
        engine.transcribe(audio[None, :])
    engine.unload()
    assert not engine.is_loaded and engine._model is None


def test_deferred_cuda_error_retries_once_on_cpu(monkeypatch):
    class Decoder:
        def __init__(self, device):
            self.device = device

        def transcribe(self, audio, **options):
            def segments():
                if self.device == "cuda":
                    raise RuntimeError("CUDA dependency missing")
                yield SimpleNamespace(text="字幕")
            return segments(), SimpleNamespace(language="zh")

    engine = create_asr_engine(device="cuda")
    engine.is_loaded = True
    engine._model = Decoder("cuda")
    engine.active_device = "cuda"
    calls = []

    def cpu(device, compute):
        calls.append((device, compute))
        engine.active_device = device
        engine._model = Decoder(device)
        engine.is_loaded = True

    monkeypatch.setattr(engine, "_open", cpu)
    assert engine.transcribe(np.zeros(16000, dtype=np.float32)) == "字幕"
    assert calls == [("cpu", "int8")]


def test_snapshots_are_pinned_and_known(tmp_path):
    manager = models.ModelManager(tmp_path)
    for name in ("tiny", "base", "small", "medium"):
        info = models._MODELS[name]
        assert len(info["revision"]) == 40
        assert len(info["files"]["model.bin"]["digest"]) == 64
        assert manager.estimate_size(name) > 60
        assert manager.get_model_path(name) == manager.get_model_path("faster-whisper-" + name)
    with pytest.raises(ValueError):
        manager.download("../outside")


@pytest.mark.parametrize("corrupt", [True, False])
def test_atomic_download_and_verification(tmp_path, monkeypatch, corrupt):
    good = b"1234"
    spec = dict(size=len(good), digest=hashlib.sha256(good).hexdigest())
    info = dict(repo="test/tiny", revision="123", files={"model.bin": spec})
    monkeypatch.setattr(models, "_MODELS", {"tiny": info})
    monkeypatch.delenv("SIMULTRANS_OFFLINE", raising=False)
    monkeypatch.setattr(models.time, "sleep", lambda _: None)
    manager = models.ModelManager(tmp_path)
    path = manager.get_model_path("tiny") / "model.bin"
    path.parent.mkdir()
    path.write_bytes(b"0000")
    progress = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, _):
            yield b"12"
            yield b"00" if corrupt else b"34"

    monkeypatch.setattr(models.requests, "get", lambda *a, **kw: Response())
    if corrupt:
        with pytest.raises(RuntimeError, match="校验"):
            manager.download("tiny")
        assert path.read_bytes() == b"0000"
    else:
        assert manager.download("tiny", lambda done, total: progress.append((done, total)))
        assert manager.is_downloaded("tiny") and path.read_bytes() == good
        assert progress == [(2, 4), (4, 4)]
    assert list(path.parent.iterdir()) == [path]
    monkeypatch.setenv("SIMULTRANS_OFFLINE", "1")
    monkeypatch.setattr(models.requests, "get", lambda *_a, **_kw: pytest.fail("network access"))
    if not corrupt:
        assert manager.download("tiny")
    path.write_bytes(b"4321")
    with pytest.raises(RuntimeError, match="离线"):
        manager.download("tiny")


def test_buffer_discards_old_segments():
    buffer = TranscriptionBuffer(max_segments=2)
    assert buffer.add_segment(" ") is None
    assert buffer.add_segment("a") == "a"
    assert buffer.add_segment(" b ") == "a b"
    assert buffer.add_segment("c") == "b c"
    buffer.clear()
    assert not buffer.current_text
