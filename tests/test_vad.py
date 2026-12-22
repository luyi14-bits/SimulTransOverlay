"""Exercise segmentation independently of the neural model, then run the ONNX model."""
import numpy as np
import pytest

from src.vad_processor import SileroVADProcessor


def scripted(monkeypatch, probabilities, **kwargs):
    """Only replace inference. Buffering, hysteresis and thresholds are real."""
    vad = SileroVADProcessor(**kwargs)
    scores = iter(probabilities)
    monkeypatch.setattr(vad, "_probability", lambda chunk: next(scores))
    return vad


def test_segment_survives_odd_blocks_with_short_internal_pause(monkeypatch):
    samples = np.arange(512 * 9, dtype=np.float32) / (512 * 9)
    vad = scripted(monkeypatch, [0, .9, .9, .9, 0, .8, .8, 0, 0], silence_threshold=.064)
    parts = [segment for i in range(0, len(samples), 313) for segment in vad.feed(samples[i:i+313])]
    assert len(parts) == 1
    np.testing.assert_array_equal(parts[0], samples)
    assert not vad.is_speech_active
    assert vad.flush() == []


def test_multiple_utterances_in_one_input(monkeypatch):
    vad = scripted(monkeypatch, [.81] * 5 + [0] * 6 + [.72] * 5 + [0] * 2, silence_threshold=.064)
    result = vad.feed(np.zeros(18 * 512, dtype=np.float32))
    assert len(result) == 2
    assert all(a.dtype == np.float32 and a.ndim == 1 for a in result)


def test_final_partial_block_does_not_add_silence(monkeypatch):
    vad = scripted(monkeypatch, [.8] * 5)
    samples = np.ones(4 * 512 + 7, np.float32)
    assert vad.feed(samples) == []
    segment, = vad.flush()
    np.testing.assert_array_equal(segment, samples)
    assert vad.flush() == []


def test_continuous_speech_is_bounded(monkeypatch):
    vad = scripted(monkeypatch, [.85] * 20, max_segment_seconds=.32)
    segments = vad.feed(np.full(20 * 512, .5, np.float32))
    assert [len(s) for s in segments] == [5120, 5120]


def test_hysteresis_and_short_noise(monkeypatch):
    vad = scripted(monkeypatch, [.42, .9, .32, .0], silence_threshold=.064)
    assert not vad.feed(np.zeros(4 * 512, np.float32))
    assert not vad.is_speech_active


def test_single_block_compatibility(monkeypatch):
    vad = scripted(monkeypatch, [.8] * 4 + [0, 0], silence_threshold=.064)
    for _ in range(4):
        assert vad.process_chunk(np.zeros(512, np.float32)) == .8
        assert not vad.should_segment()
    for _ in range(2):
        vad.process_chunk(np.zeros(512, np.float32))
    assert vad.should_segment()
    assert vad.pop_segment().size == 6 * 512
    assert not vad.should_segment()


@pytest.mark.parametrize("chunk", [np.zeros(256, np.float32), np.zeros((512, 1), np.float32),
                                   np.zeros(512, np.float64)])
def test_bad_input_is_rejected(chunk):
    with pytest.raises(ValueError):
        SileroVADProcessor().process_chunk(chunk)


def test_bundled_silero_matches_reference_across_frames():
    from faster_whisper.vad import get_vad_model
    # Use the bundled model's full-clip interface on a separate copy. A stream
    # needs to retain both recurrent tensors and 64 samples of context per step.
    samples = np.random.default_rng(1).normal(0, .02, (12, 512)).astype(np.float32)
    samples[-1, -64:] = 0
    expected = get_vad_model()(samples.copy().ravel()).ravel()
    vad = SileroVADProcessor()
    vad.load_model()
    actual = [vad.process_chunk(chunk) for chunk in samples]
    np.testing.assert_allclose(actual, expected, atol=1e-5)
    vad.reset()
    assert vad.feed(np.zeros(16000, np.float32)) == []
    assert not vad.flush()
