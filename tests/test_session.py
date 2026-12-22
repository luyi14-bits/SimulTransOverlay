"""Opt in to local CPU inference with SIMULTRANS_TEST_WAV=<short English speech WAV>."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import os
from pathlib import Path
import re
import time

import av
import numpy as np
import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from main import run_live
from src import audio_capture
from src.config_loader import DEFAULTS
from src.session import SimulTransPipeline, replay
from src.subtitle_overlay import SubtitleOverlay


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("SIMULTRANS_OFFLINE", "1")


@pytest.fixture
def app():
    qt = QApplication.instance() or QApplication([])
    assert qt.platformName() == "offscreen"
    return qt


@pytest.fixture
def speech():
    path = os.environ.get("SIMULTRANS_TEST_WAV")
    if not path:
        pytest.skip("Set SIMULTRANS_TEST_WAV and install tiny and en→zh models locally")
    assert Path(path).is_file(), path
    return Path(path)


@pytest.fixture
def overlay(app):
    window = SubtitleOverlay(DEFAULTS["overlay"])
    window.show()
    yield window
    window.close()
    app.processEvents()


def _check_captions(app, overlay, captions, metrics):
    app.processEvents()
    assert captions and metrics.translation_count == len(captions)
    assert metrics.asr_inference_count >= len(captions)
    assert metrics.processed_chunks > 0 and metrics.dropped_frames == 0
    for item in captions:
        assert item.language == "en" and item.translated and item.source.strip()
        assert item.text != item.source and re.search(r"[\u4e00-\u9fff]", item.text)
    label = overlay.current_label
    assert label.isVisible() and label.text() == captions[-1].text
    assert not overlay.grab().isNull()


@pytest.fixture
def output(overlay):
    captions = []

    def receive(item):
        captions.append(item)
        overlay.show_text(item.text)

    return captions, receive


def test_replay_drains_to_visible_offscreen_subtitle(speech, app, overlay, output):
    captions, receive = output
    metrics = replay(speech, deepcopy(DEFAULTS), receive, overlay.show_status)
    _check_captions(app, overlay, captions, metrics)


class SyntheticLoopback(audio_capture.AudioCapture):
    """Replace only the physical endpoint. Keep the production callback contract."""

    def start(self):
        self.is_running = True

    def play(self, path):
        converter = av.AudioResampler(format="fltp", layout="stereo", rate=self.sample_rate)
        with av.open(str(path)) as media:
            parts = [out.to_ndarray() for frame in media.decode(audio=0)
                     for out in converter.resample(frame)]
            parts.extend(out.to_ndarray() for out in converter.resample(None))
        # Silence closes the final utterance on a still-open device.
        parts.append(np.zeros((2, self.sample_rate), np.float32))
        data = np.concatenate(parts, axis=1)
        for start in range(0, data.shape[1], self.blocksize):
            block = data[:, start:start + self.blocksize]
            self._callback(block)
            block.fill(0)  # Simulate immediate reuse of the audio driver's buffer.
            time.sleep(0.01)


def test_live_callbacks_translate_then_disconnect_and_stop(speech, app, overlay, output, monkeypatch):
    monkeypatch.setattr(audio_capture, "AudioCapture", SyntheticLoopback)
    captions, receive = output
    session = SimulTransPipeline(deepcopy(DEFAULTS), receive, overlay.show_status)
    try:
        session.start()
        device = session.capture
        assert device.is_running
        with ThreadPoolExecutor(max_workers=1) as callbacks:
            playback = callbacks.submit(device.play, speech)
            deadline = time.monotonic() + 60
            while not session.error:
                app.processEvents()
                if playback.done() and not any(w.input_queue.unfinished_tasks for w in session.workers):
                    break
                assert time.monotonic() < deadline, "live speech pipeline did not drain"
                time.sleep(0.01)
            playback.result()
            assert not session.error
            _check_captions(app, overlay, captions, session.metrics)
            callbacks.submit(device._fail, OSError("loopback disconnected")).result()
            app.processEvents()
            assert "loopback disconnected" in session.error
            assert overlay.status_label.isVisible()
            assert "loopback disconnected" in overlay.status_label.text()
    finally:
        session.stop()
    session.stop()
    assert not session.capture.is_running and not session.engine.is_loaded
    assert all(not w.is_running and not w._thread.is_alive() for w in session.workers)
    count = session.metrics.processed_chunks
    device._callback(np.zeros((2, device.blocksize), np.float32))
    assert session.metrics.processed_chunks == count


def test_failed_device_startup_remains_visible_after_queued_statuses(app, monkeypatch, tmp_path):
    monkeypatch.setenv("SIMULTRANS_MODEL_DIR", str(tmp_path))

    class Unavailable(audio_capture.AudioCapture):
        def start(self):
            raise OSError("test loopback unavailable")

    monkeypatch.setattr(audio_capture, "AudioCapture", Unavailable)
    messages = []

    def inspect_overlay():
        for window in app.topLevelWidgets():
            if isinstance(window, SubtitleOverlay) and window.status_label.isVisible():
                messages.append(window.status_label.text())
        app.quit()

    # Sample after earlier worker messages have passed through Qt's event queue.
    QTimer.singleShot(100, lambda: QTimer.singleShot(0, inspect_overlay))
    assert run_live(deepcopy(DEFAULTS), tmp_path / "config.yaml") == 0
    assert len(messages) == 1 and "test loopback unavailable" in messages[0]


def test_missing_offline_model_aborts_replay_and_rejects_more_input(tmp_path, monkeypatch):
    monkeypatch.setenv("SIMULTRANS_MODEL_DIR", str(tmp_path))
    captions = []
    session = SimulTransPipeline(deepcopy(DEFAULTS), captions.append, lambda _: None, realtime=False)
    try:
        session.start()
        assert session.abort.wait(10), "the failed ASR worker must cancel the other stages"
        with pytest.raises(RuntimeError, match="离线模式.*tiny"):
            session.feed(np.zeros(512, np.float32), 16000)
    finally:
        session.stop()
    assert not captions and not session.engine.is_loaded
    assert all(not w.is_running for w in session.workers)
