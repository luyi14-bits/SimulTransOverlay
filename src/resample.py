"""Continuous, anti-aliased conversion to float32 16 kHz mono with PyAV."""

import numpy as np

OUTPUT_RATE = 16000


def validate_audio_format(audio: np.ndarray, sample_rate: int) -> None:
    if not isinstance(sample_rate, (int, np.integer)) or not 8000 <= sample_rate <= 768000:
        raise ValueError(f"Invalid sample_rate={sample_rate}")
    if audio.dtype != np.float32:
        raise ValueError(f"Expected dtype=float32, got {audio.dtype}")
    if audio.ndim not in (1, 2) or audio.ndim == 2 and not 1 <= audio.shape[0] <= 64:
        raise ValueError(f"Expected (channels, samples) or mono audio, got {audio.shape}")


class StreamingResampler:
    """Retain filter history and fractional sample offsets across callbacks."""

    def __init__(self, sample_rate: int):
        import av
        self.sample_rate = sample_rate
        self._filter = av.AudioResampler(format="fltp", layout="mono", rate=OUTPUT_RATE)
        self._started = False

    def _read(self, frame) -> np.ndarray:
        parts = [f.to_ndarray().ravel() for f in self._filter.resample(frame)]
        return np.concatenate(parts) if parts else np.empty(0, np.float32)

    def process(self, audio: np.ndarray) -> np.ndarray:
        import av
        validate_audio_format(audio, self.sample_rate)
        if not audio.size:
            return np.empty(0, np.float32)
        mono = audio if audio.ndim == 1 else np.mean(audio, axis=0, dtype=np.float32)
        if self.sample_rate == OUTPUT_RATE:
            return np.ascontiguousarray(mono)
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(mono[None, :]),
                                          format="fltp", layout="mono")
        frame.sample_rate = int(self.sample_rate)
        self._started = True
        return self._read(frame)

    def flush(self) -> np.ndarray:
        """Drain the final filter delay. Use a new instance for the next stream."""
        if not self._started:
            return np.empty(0, np.float32)
        self._started = False
        return self._read(None)


def resample_to_16khz(audio: np.ndarray, sample_rate: int = 48000) -> np.ndarray:
    """Convert a complete recording. Use StreamingResampler for live blocks."""
    converter = StreamingResampler(sample_rate)
    return np.concatenate([converter.process(audio), converter.flush()])
