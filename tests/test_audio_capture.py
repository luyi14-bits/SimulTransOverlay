"""Exercise the real adapter against controlled PortAudio device descriptions."""
import threading
from unittest.mock import MagicMock

import numpy as np
import pytest

from src import audio_capture as ac


@pytest.fixture
def system(monkeypatch):
    speaker = dict(index=8, name="Speaker [Loopback]", hostApi=2, isLoopbackDevice=True,
                   defaultSampleRate=192000.0, maxInputChannels=2)
    virtual = dict(speaker, index=9, name="Sonar Gaming [Loopback]",
                   defaultSampleRate=44100.0, maxInputChannels=8)
    mic = dict(speaker, name="Microphone", index=4, isLoopbackDevice=False)
    port = MagicMock()
    port.__enter__.return_value = port
    port.get_default_wasapi_loopback.return_value = speaker
    port.get_loopback_device_info_generator.return_value = [mic, virtual, speaker]
    port.get_host_api_info_by_type.return_value = {"index": 2}
    monkeypatch.setattr(ac, "_open_portaudio", lambda: port)
    return port


def test_automatic_uses_default_playback_not_first_device(system):
    assert ac.find_best_device() == 8
    assert {d["index"] for d in ac.list_loopback_devices()} == {8, 9}
    assert ac.find_device_by_name("Gaming") == 9
    assert ac.find_device_by_name("Microphone") is None


def test_no_output_never_opens_default_microphone(system):
    system.get_default_wasapi_loopback.side_effect = LookupError("not available")
    with pytest.raises(RuntimeError):
        ac.AudioCapture().start()
    system.open.assert_not_called()
    system.terminate.assert_called_once()


def test_wrong_device_or_not_loopback_is_rejected(system):
    with pytest.raises(RuntimeError):
        ac.AudioCapture(device_name="missing device").start()
    system.get_default_wasapi_loopback.return_value["isLoopbackDevice"] = False
    with pytest.raises(RuntimeError):
        ac.AudioCapture().start()
    system.open.assert_not_called()


def test_native_stream_format_and_cleanup(system):
    capture = ac.AudioCapture()
    blocks = []
    capture.set_callback(blocks.append)
    capture.start()
    capture.start()
    try:
        system.open.assert_called_once()
        options = system.open.call_args.kwargs
        assert options["input_device_index"] == 8 and options["input"] is True
        assert (options["rate"], options["channels"], options["frames_per_buffer"]) == (192000, 2, 6144)
        data = np.arange(16, dtype=np.float32).reshape(8, 2)
        options["stream_callback"](data.tobytes(), len(data), None, 0)
        np.testing.assert_array_equal(blocks[0], data.T)
        assert capture.captured_frames == 8
    finally:
        capture.stop()
        capture.stop()
    assert not capture.is_running
    system.open.return_value.close.assert_called_once()
    system.terminate.assert_called_once()


def test_explicit_multichannel_selection(system):
    capture = ac.AudioCapture(device_name="[31] Sonar Gaming [Loopback]")
    capture.start()
    try:
        assert (capture.sample_rate, capture.channels) == (44100, 8)
        assert system.open.call_args.kwargs["input_device_index"] == 9
    finally:
        capture.stop()


def test_broken_driver_releases_port(system):
    system.open.side_effect = OSError("unsupported rate")
    capture = ac.AudioCapture()
    with pytest.raises(RuntimeError, match="unsupported rate"):
        capture.start()
    assert not capture.is_running
    system.terminate.assert_called_once()


def test_callback_failure_reaches_owner(system):
    capture = ac.AudioCapture()
    errors = []
    capture.set_error_callback(errors.append)
    capture.start()
    try:
        system.open.call_args.kwargs["stream_callback"](b"bad", 5, None, 0)
        assert errors and not capture.is_running
    finally:
        capture.stop()


def test_pause_in_playback_still_delivers_silence(system):
    capture = ac.AudioCapture()
    silence = threading.Event()
    capture.set_callback(lambda audio: silence.set() if not audio.any() else None)
    capture.start()
    try:
        system.open.call_args.kwargs["stream_callback"](np.ones((4, 2), np.float32).tobytes(), 4, None, 0)
        assert silence.wait(timeout=1)
        assert capture.captured_frames == 4
    finally:
        capture.stop()
