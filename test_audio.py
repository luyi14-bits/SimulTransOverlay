"""Check playback loopback locally. No audio or transcripts are saved."""

import argparse
import queue
import time

from src.audio_capture import AudioCapture, list_loopback_devices
from src.resample import StreamingResampler
from src.vad_processor import SileroVADProcessor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="show only WASAPI loopback endpoints")
    parser.add_argument("--device", default="auto", help="playback name or auto")
    parser.add_argument("--seconds", type=float, default=5)
    parser.add_argument("--vad", action="store_true", help="also count speech segments via local ONNX")
    args = parser.parse_args()
    if args.list:
        for d in list_loopback_devices():
            print(f"[{d['index']}] {d['name']} ({d['sample_rate']} Hz, {d['channels']} channels)")
        return
    if not 0 < args.seconds <= 600:
        parser.error("--seconds must be positive and no greater than 600")

    capture = AudioCapture(device_name=args.device)
    errors = queue.SimpleQueue()
    capture.set_error_callback(errors.put)
    blocks = queue.Queue(maxsize=128)
    if args.vad:
        vad = SileroVADProcessor()
        vad.load_model()
        capture.set_callback(blocks.put_nowait)

    segments = 0
    try:
        capture.start()
        print(f"WASAPI loopback open, {capture.sample_rate} Hz, {capture.channels} channels")
        if args.vad:
            resampler = StreamingResampler(capture.sample_rate)
        deadline = time.monotonic() + args.seconds
        while capture.is_running and time.monotonic() < deadline:
            if not args.vad:
                time.sleep(0.05)
                continue
            try:
                block = blocks.get(timeout=0.1)
            except queue.Empty:
                continue
            segments += len(vad.feed(resampler.process(block)))
    finally:
        capture.stop()

    if not errors.empty():
        raise SystemExit(f"WASAPI failed: {errors.get()}")
    if not capture.captured_frames:
        raise SystemExit("No playback frames. Check that the selected output is playing and try again.")
    print(f"Received {capture.captured_frames} hardware frames")
    if args.vad:
        while not blocks.empty():
            segments += len(vad.feed(resampler.process(blocks.get_nowait())))
        segments += len(vad.feed(resampler.flush())) + len(vad.flush())
        print(f"Detected {segments} speech segments")


if __name__ == "__main__":
    main()
