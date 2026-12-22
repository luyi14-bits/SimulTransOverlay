"""Online Silero VAD using the ONNX model distributed with faster-whisper."""

from collections import deque
import math

import numpy as np


class SileroVADProcessor:
    """Classify continuous 16 kHz audio and return bounded utterances.

    Each capture stream owns its recurrent state. The immutable inference
    session can be shared by streams. Silence thresholds are in seconds.
    """

    sample_rate = 16000
    chunk_size = 512
    context_size = 64
    _chunk_duration = chunk_size / sample_rate

    def __init__(self, silence_threshold: float = 0.5, max_segment_seconds: float = 8.0):
        if not 0 < silence_threshold <= 30 or not 0.1 <= max_segment_seconds <= 60:
            raise ValueError("Expected silence in (0, 30] and max segment in [0.1, 60] seconds")
        self.silence_threshold = silence_threshold
        self._max_blocks = math.ceil(max_segment_seconds / self._chunk_duration)
        self._model = None
        self.reset()

    def reset(self) -> None:
        """Discard buffered audio and state when switching sources."""
        self._h = np.zeros((1, 1, 128), np.float32)
        self._c = np.zeros_like(self._h)
        self._context = np.zeros(self.context_size, np.float32)
        self._partial = np.empty(0, np.float32)
        self._preroll = deque(maxlen=5)  # 160 ms before onset
        self._speech_buffer = []
        self._silent_blocks = self._voiced_blocks = 0

    @property
    def is_speech_active(self) -> bool:
        return bool(self._speech_buffer)

    @property
    def silence_duration(self) -> float:
        return self._silent_blocks * self._chunk_duration

    def load_model(self) -> None:
        """Use the same local Silero graph and CPU session as faster-whisper."""
        if self._model is None:
            from faster_whisper.vad import get_vad_model

            session = get_vad_model().session
            if {entry.name for entry in session.get_inputs()} != {"input", "h", "c"}:
                raise RuntimeError("Unsupported Silero graph. Install the matching faster-whisper version.")
            self._model = session

    def _probability(self, chunk: np.ndarray) -> float:
        self.load_model()
        window = np.concatenate((self._context, chunk)).reshape(1, -1)
        score, self._h, self._c = self._model.run(
            None, {"input": window, "h": self._h, "c": self._c},
        )
        self._context[:] = chunk[-self.context_size:]
        return float(score.item())

    def process_chunk(self, audio_chunk: np.ndarray) -> float:
        """Classify exactly one frame. For arbitrary block sizes use feed()."""
        if audio_chunk.dtype != np.float32 or audio_chunk.shape != (self.chunk_size,):
            raise ValueError("Expected 512 samples of float32 mono audio at 16 kHz")
        score = self._probability(audio_chunk)
        chunk = audio_chunk.copy()  # Do not retain a view of a potentially long recording.
        if not self.is_speech_active:
            if score < 0.5:
                self._preroll.append(chunk)
                return score
            self._speech_buffer.extend(self._preroll)
            self._preroll.clear()

        self._speech_buffer.append(chunk)
        # A lower release threshold avoids chattering near the onset threshold.
        if score >= 0.35:
            self._silent_blocks = 0
            self._voiced_blocks += 1
        else:
            self._silent_blocks += 1
        return score

    def should_segment(self) -> bool:
        return self.is_speech_active and (
            self.silence_duration >= self.silence_threshold
            or len(self._speech_buffer) >= self._max_blocks
        )

    def pop_segment(self) -> np.ndarray:
        """Keep short internal pauses and at most 128 ms of trailing silence."""
        frames = self._speech_buffer
        trim = max(0, self._silent_blocks - 4)
        voiced = self._voiced_blocks
        self._speech_buffer = []
        self._silent_blocks = self._voiced_blocks = 0
        if voiced < 3:  # Ignore isolated noise shorter than 96 ms.
            return np.empty(0, np.float32)
        return np.concatenate(frames[:len(frames) - trim])

    def feed(self, samples: np.ndarray) -> list[np.ndarray]:
        """Return all complete utterances and retain a partial frame across blocks."""
        if samples.ndim != 1 or samples.dtype != np.float32:
            raise ValueError("Expected a 1-D float32 audio block at 16 kHz")
        if self._partial.size:
            samples = np.concatenate((self._partial, samples))
        end = len(samples) - len(samples) % self.chunk_size
        self._partial = samples[end:].copy()
        segments = []
        for start in range(0, end, self.chunk_size):
            self.process_chunk(samples[start:start + self.chunk_size])
            if self.should_segment():
                segment = self.pop_segment()
                if segment.size:
                    segments.append(segment)
        return segments

    def flush(self) -> list[np.ndarray]:
        """Finish an input stream without dropping the last words."""
        if self._partial.size:
            self.process_chunk(np.pad(self._partial, (0, self.chunk_size - self._partial.size)))
            if self.is_speech_active:
                self._speech_buffer[-1] = self._partial
        segment = self.pop_segment()
        self.reset()
        return [segment] if segment.size else []
