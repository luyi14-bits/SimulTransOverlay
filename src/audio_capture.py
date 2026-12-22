"""Windows WASAPI render-loopback capture with no microphone fallback."""

import logging
import re
import threading
import time
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)
BLOCK_SECONDS = 0.032
PAUSE_AFTER = 0.1


def _open_portaudio():
    # Keep the file-input pipeline usable on systems without a Windows audio driver.
    import pyaudiowpatch as pa
    return pa.PyAudio()


def _is_loopback(device, host_index):
    return (device.get("isLoopbackDevice") and device["hostApi"] == host_index
            and device["maxInputChannels"] > 0 and device["defaultSampleRate"] > 0)


def _devices(port):
    import pyaudiowpatch as pa
    host = port.get_host_api_info_by_type(pa.paWASAPI)["index"]
    return [d for d in port.get_loopback_device_info_generator() if _is_loopback(d, host)]


def _resolve(port, name):
    import pyaudiowpatch as pa
    if not name or name.strip().lower() == "auto":
        # The normal output index is not a recording endpoint.
        dev = port.get_default_wasapi_loopback()
        host = port.get_host_api_info_by_type(pa.paWASAPI)["index"]
        if _is_loopback(dev, host):
            return dev
        raise LookupError("Windows default playback device has no WASAPI loopback")

    # Older versions persisted the combo box label. PortAudio indices may
    # change after reboot, so use the device name and require a unique match.
    name = re.sub(r"^\[\d+\]\s*", "", name.strip()).strip().casefold()
    if not name:
        raise LookupError("A playback device name is required")
    devices = _devices(port)
    exact = [d for d in devices if d["name"].casefold() == name]
    matches = exact or [d for d in devices if name in d["name"].casefold()]
    if len(matches) != 1:
        raise LookupError("Selected WASAPI output is missing or ambiguous. Select an output or auto.")
    return matches[0]


def list_loopback_devices() -> list[dict]:
    """Return the real WASAPI loopback inputs, never regular inputs."""
    try:
        with _open_portaudio() as port:
            return sorted(
                ({"name": d["name"], "index": d["index"], "channels": d["maxInputChannels"],
                  "sample_rate": round(d["defaultSampleRate"])} for d in _devices(port)),
                key=lambda d: d["name"].casefold(),
            )
    except (ImportError, OSError, LookupError, ValueError) as exc:
        logger.warning("No WASAPI playback devices available: %s", exc)
        return []


def find_device_by_name(name_substring: str) -> Optional[int]:
    try:
        with _open_portaudio() as port:
            return _resolve(port, name_substring)["index"]
    except (ImportError, OSError, LookupError, ValueError) as exc:
        logger.warning("Cannot select WASAPI output: %s", exc)
        return None


def find_best_device() -> Optional[int]:
    return find_device_by_name("auto")


class AudioCapture:
    """Emit float32 (channels, frames) blocks at the selected device's native rate.

    Callbacks run off the UI thread. Keep them nonblocking and let the owner
    stop the device from its control thread, including after a callback error.
    """

    def __init__(self, device_name: Optional[str] = None, mic_enabled: bool = False,
                 mic_ratio: float = 0.3):
        if mic_enabled:
            logger.warning("Microphone mixing is unsupported. Only playback audio is captured.")
        self.device_name = device_name
        self.sample_rate = 48000
        self.channels = 2
        self.blocksize = round(self.sample_rate * BLOCK_SECONDS)
        self.is_running = False
        self.captured_frames = 0
        self.active_device_name = "unknown"
        self._port = self._stream = self._watcher = None
        self._callback = self._on_error = None
        self._stop = threading.Event()
        self._delivery = threading.Lock()
        self._last_data = None

    def set_callback(self, callback):
        self._callback = callback

    def set_error_callback(self, callback):
        self._on_error = callback

    def start(self):
        if self.is_running:
            return
        self.stop()
        self._stop.clear()
        self._last_data = None
        self.captured_frames = 0
        try:
            import pyaudiowpatch as pa
            self._port = _open_portaudio()
            dev = _resolve(self._port, self.device_name)
            self.active_device_name = dev["name"]
            self.sample_rate = round(dev["defaultSampleRate"])
            self.channels = int(dev["maxInputChannels"])
            self.blocksize = round(self.sample_rate * BLOCK_SECONDS)
            self._stream = self._port.open(
                format=pa.paFloat32, channels=self.channels, rate=self.sample_rate,
                frames_per_buffer=self.blocksize, input=True, input_device_index=dev["index"],
                start=False, stream_callback=self._audio_callback,
            )
            self.is_running = True
            self._stream.start_stream()
            self._watcher = threading.Thread(target=self._watch, daemon=True,
                                             name="wasapi-monitor")
            self._watcher.start()
            logger.info("WASAPI loopback started, device %d, %d Hz, %d channels",
                        dev["index"], self.sample_rate, self.channels)
        except Exception as exc:
            self.stop()
            raise RuntimeError(f"Failed to start WASAPI loopback: {exc}") from exc

    def stop(self):
        self._stop.set()
        self.is_running = False
        if self._watcher and self._watcher.is_alive() and self._watcher != threading.current_thread():
            self._watcher.join()
        self._watcher = None
        stream, port = self._stream, self._port
        self._stream = self._port = None
        if stream is not None:
            for close in (stream.stop_stream, stream.close):
                try:
                    close()
                except OSError as exc:
                    logger.warning("Error closing loopback: %s", exc)
        if port is not None:
            port.terminate()

    def _fail(self, exc):
        if not self._stop.is_set():
            self._stop.set()
            self.is_running = False
            logger.error("WASAPI callback failed: %s", exc)
            if self._on_error:
                self._on_error(str(exc))

    def _audio_callback(self, data, frames, time_info, status):
        import pyaudiowpatch as pa
        if self._stop.is_set():
            return None, pa.paComplete
        try:
            samples = np.frombuffer(data, dtype=np.float32).reshape(frames, self.channels)
            with self._delivery:
                self.captured_frames += frames
                self._last_data = time.monotonic()
                if self._callback:
                    self._callback(samples.T)
            return None, pa.paContinue
        except Exception as exc:
            self._fail(exc)
            return None, pa.paAbort

    def _watch(self):
        # Some endpoints produce no callback at all when playback stops. Feed
        # silence to end the last utterance without playing any sound ourselves.
        silence = np.zeros((self.channels, self.blocksize), dtype=np.float32)
        silence.flags.writeable = False
        try:
            while not self._stop.wait(BLOCK_SECONDS):
                if not self._stream.is_active():
                    raise RuntimeError("WASAPI playback stream stopped. Check the output device.")
                with self._delivery:
                    if self._last_data is not None and self._callback:
                        gap = time.monotonic() - self._last_data
                        if gap >= PAUSE_AFTER:
                            self._callback(silence)
        except Exception as exc:
            self._fail(exc)
