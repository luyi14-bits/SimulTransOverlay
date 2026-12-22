"""The live capture and file replay paths share every processing stage."""
from dataclasses import dataclass
import logging
import queue
import threading
import time

from . import is_offline_bundle
from .asr_engine import create_asr_engine
from .pipeline import MemoryMonitor, ModelLifecycleManager, PipelineMetrics, PipelineWorker
from .resample import StreamingResampler
from .translator import create_translator
from .vad_processor import SileroVADProcessor

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Caption:
    source: str
    language: str
    text: str
    translated: bool


class _Segments(PipelineWorker):
    def __init__(self, owner):
        super().__init__("vad", owner.audio, owner.segments, **owner.options)
        self.vad = SileroVADProcessor(owner.config["vad"]["silence_threshold"])
        self.converter = None

    def on_start(self):
        self.vad.load_model()

    def process_item(self, item):
        rate, chunk = item
        if not self.converter or self.converter.sample_rate != rate:
            self.converter = StreamingResampler(rate)
            self.vad.reset()
        for segment in self.vad.feed(self.converter.process(chunk)):
            self.emit(segment)

    def on_finish(self, drain):
        if drain and self.converter and self.exception is None:
            for segment in self.vad.feed(self.converter.flush()) + self.vad.flush():
                self.emit(segment)


class _Speech(PipelineWorker):
    def __init__(self, owner):
        super().__init__("asr", owner.segments, owner.text, **owner.options)
        self.owner = owner
        self.engine = owner.engine
        self.lifecycle = ModelLifecycleManager(300, self._load, self.engine.unload)
        self.last_progress = -1
        self.last_check = time.monotonic()
        self.memory = MemoryMonitor()

    def _progress(self, count, total):
        percent = count * 100 // total
        if self.realtime and self.owner.stopping.is_set():
            raise InterruptedError("已停止下载")
        if percent != self.last_progress:
            self.owner.status(f"正在下载语音模型 {self.engine.model_size} · {percent}%")
            self.last_progress = percent

    def _load(self):
        self.owner.status("正在加载语音模型…")
        if self.engine.name == "faster-whisper":
            self.engine.load_model(self._progress)
        else:
            self.engine.load_model()
        if self.realtime and not self.owner.error:
            prefix = "离线版 · " if is_offline_bundle() else ""
            self.owner.status(prefix + "正在监听系统播放声音 · 等待语音")

    def on_start(self):
        # Never run network or model initialization on the GUI thread.
        self.lifecycle.load_model()

    def on_idle(self):
        self.lifecycle.auto_manage()
        if time.monotonic() - self.last_check > 60:
            self.memory.check()
            self.last_check = time.monotonic()

    def process_item(self, segment):
        self.lifecycle.load_model()
        start = time.perf_counter()
        text = self.engine.transcribe(segment).strip()
        self.lifecycle.mark_activity()
        self.owner.metrics.record_asr_latency((time.perf_counter() - start) * 1000)
        self.owner.metrics.asr_inference_count += 1
        if text:
            language = getattr(self.engine, "detected_language", None) or self.engine.language
            return text, language

    def on_finish(self, drain):
        self.lifecycle.unload_model()


class _Translations(PipelineWorker):
    def __init__(self, owner):
        super().__init__("translation", owner.text, **owner.options)
        self.owner = owner
        self.translator = owner.translator
        self.last_activity = time.monotonic()

    def process_item(self, item):
        text, language = item
        start = time.perf_counter()
        try:
            translation = self.translator.translate(text, source_lang=language)
            if not translation:
                raise RuntimeError("没有可显示的译文")
        except Exception as exc:
            if not self.realtime:
                raise RuntimeError(f"翻译未完成。{exc}") from exc
            if self.owner.stopping.is_set():
                return
            # A status signal sent after this caption would hide the fallback.
            log.warning("Showing original text after %s", type(exc).__name__)
            self.owner.caption(Caption(text, language, "【原文】" + text, False))
            return
        self.last_activity = time.monotonic()
        self.owner.metrics.record_translation_latency((time.perf_counter() - start) * 1000)
        self.owner.metrics.translation_count += 1
        self.owner.caption(Caption(text, language, translation,
                                   language != self.owner.config["translation"]["target_language"]))

    def on_idle(self):
        if time.monotonic() - self.last_activity >= 300:
            self.translator.unload()
            self.last_activity = time.monotonic()

    def on_finish(self, drain):
        self.translator.unload()


class SimulTransPipeline:
    """Keep hardware and Qt at the edges. Audio callbacks only enqueue copied buffers."""

    def __init__(self, config, caption, status, *, realtime=True):
        self.config = config
        self.caption = caption
        self._status = status
        self.error = None
        self.abort = threading.Event()
        self.realtime = realtime
        self.metrics = PipelineMetrics()
        self.options = dict(on_error=self.fail, realtime=realtime, abort=self.abort)
        self.audio = queue.Queue(100)
        self.segments = queue.Queue(10)
        self.text = queue.Queue(10)
        self.capture = None
        self.stopping = threading.Event()
        asr = config["asr"]
        self.engine = create_asr_engine(
            engine_name=asr["engine"], model_size=asr["model"], language=asr["language"],
            device=asr["device"], compute_type=asr["compute_type"],
        )
        self.translator = create_translator(
            engine=config["translation"]["engine"], source_lang=asr["language"],
            target_lang=config["translation"]["target_language"], progress=self._translation_progress,
        )
        self.workers = (_Segments(self), _Speech(self), _Translations(self))

    def _translation_progress(self, message):
        if self.realtime and self.stopping.is_set():
            raise InterruptedError("已停止下载")
        self.status(message)

    def status(self, message):
        if not self.stopping.is_set() and not self.error:
            self._status(message)

    def fail(self, message):
        if not self.error:
            self.error = str(message) or "未知错误"
        if not self.realtime:
            self.abort.set()
        if not self.stopping.is_set():
            self._status("处理失败 · " + self.error[:190])

    def start(self):
        if self.stopping.is_set():
            raise RuntimeError("已停止的字幕任务无法再次启动")
        if self.capture or any(w.is_running for w in self.workers):
            return
        try:
            # Opening the endpoint first prevents stale model progress from masking
            # a failed device startup. Early callbacks are buffered in self.audio.
            if self.realtime:
                from .audio_capture import AudioCapture
                self.capture = AudioCapture(device_name=self.config["audio"]["device_name"])
                self.capture.set_callback(self._capture_frame)
                self.capture.set_error_callback(self.fail)
                self.capture.start()
            for worker in reversed(self.workers):
                worker.start()
        except Exception:
            self.stop()
            raise

    def _capture_frame(self, data):
        if self.stopping.is_set():
            return
        try:
            frame = self.capture.sample_rate, data.copy()
            self.audio.put_nowait(frame)
        except queue.Full:
            try:
                self.audio.get_nowait()
                self.audio.task_done()
                self.metrics.dropped_frames += 1
            except queue.Empty:
                pass
            try:
                self.audio.put_nowait(frame)
            except queue.Full:
                self.metrics.dropped_frames += 1
        self.metrics.processed_chunks += 1

    def feed(self, data, rate):
        """File replay has no real-time deadline. Never silently drop an input block."""
        if self.realtime or self.stopping.is_set():
            raise RuntimeError("通道未处于文件回放模式")
        while not self.error:
            try:
                self.audio.put((rate, data), timeout=0.25)
                self.metrics.processed_chunks += 1
                return
            except queue.Full:
                if not all(w.is_running for w in self.workers):
                    break
        raise RuntimeError(self.error or "音频处理线程提前退出")

    def stop(self):
        if self.stopping.is_set():
            return
        self.stopping.set()
        if self.capture is not None:
            try:
                self.capture.stop()
            except Exception as exc:
                self.fail(exc)
        for worker in self.workers:
            if not worker.stop(drain=not self.realtime, timeout=2 if self.realtime else 300):
                self.fail(f"{worker.name} 未能按时退出")
        log.info("Stopped. Input blocks %d, dropped %d, transcriptions %d, captions %d",
                 self.metrics.processed_chunks,
                 self.metrics.dropped_frames + sum(w.dropped for w in self.workers),
                 self.metrics.asr_inference_count, self.metrics.translation_count)


def replay(path, config, caption, status):
    """Decode media to planar float, preserving the actual rate for the streaming resampler."""
    import av
    pipeline = SimulTransPipeline(config, caption, status, realtime=False)
    try:
        pipeline.start()
        with av.open(str(path)) as media:
            if not media.streams.audio:
                raise ValueError("文件中找不到音频流")
            converter = av.AudioResampler(format="fltp")
            for frame in media.decode(audio=0):
                for part in converter.resample(frame):
                    pipeline.feed(part.to_ndarray(), part.sample_rate)
            for part in converter.resample(None):
                pipeline.feed(part.to_ndarray(), part.sample_rate)
    finally:
        pipeline.stop()
    if pipeline.error:
        raise RuntimeError(pipeline.error)
    return pipeline.metrics
