"""Async pipeline module for SimulTransOverlay.

Provides thread-safe, queue-based 4-stage pipeline:
Audio Capture → VAD Processing → ASR Inference → UI Update

Features:
- Thread isolation with queue.Queue per stage
- Backpressure handling (discard oldest when overloaded)
- Memory water level monitoring + GC trigger
- Model hot-unload on idle, hot-reload on activity
"""

import gc
import logging
import queue
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import psutil

logger = logging.getLogger(__name__)


@dataclass
class PipelineMetrics:
    """Pipeline performance metrics."""
    dropped_frames: int = 0
    processed_chunks: int = 0
    asr_inference_count: int = 0
    translation_count: int = 0
    asr_latency_ms: list = field(default_factory=list)
    translation_latency_ms: list = field(default_factory=list)
    memory_usage_mb: list = field(default_factory=list)
    queue_depth: dict = field(default_factory=dict)

    def record_asr_latency(self, ms: float):
        self.asr_latency_ms.append(ms)
        if len(self.asr_latency_ms) > 1000:
            self.asr_latency_ms.pop(0)

    def record_translation_latency(self, ms: float):
        self.translation_latency_ms.append(ms)
        if len(self.translation_latency_ms) > 1000:
            self.translation_latency_ms.pop(0)


_STOP = object()


class PipelineWorker(ABC):
    """One stage, one owner thread. Drain in order without processing on the GUI thread."""

    def __init__(self, name, input_queue, output_queue=None, max_queue_size=10,
                 on_error=None, realtime=True, abort=None):
        self.name = name
        self.input_queue = input_queue
        self.output_queue = output_queue
        self.max_queue_size = max_queue_size
        self._thread = None
        self._stop_event = threading.Event()
        self._drain = True
        self.is_running = False
        self.exception = None
        self.on_error = on_error
        self.realtime = realtime
        self.abort = abort or threading.Event()
        self.dropped = 0

    @abstractmethod
    def process_item(self, item):
        """Return one output or call emit() for a variable number of outputs."""

    def on_start(self):
        pass

    def on_idle(self):
        pass

    def on_finish(self, drain):
        pass

    def start(self):
        if self._thread is not None:
            return
        self.is_running = True
        self._thread = threading.Thread(target=self._run_loop, name=self.name, daemon=True)
        self._thread.start()

    def stop(self, drain=True, timeout=5.0):
        if not self._thread or not self._thread.is_alive():
            return True
        self._drain = drain
        self._stop_event.set()
        try:
            self.input_queue.put_nowait(_STOP)
        except queue.Full:
            pass  # The worker checks the flag again after consuming each item.
        if threading.current_thread() is self._thread:
            return False
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def emit(self, result):
        if self.output_queue is None or result is None:
            return
        if not self.realtime:
            # Stop waiting if a downstream decoder could not start.
            while not self.abort.is_set():
                try:
                    self.output_queue.put(result, timeout=0.25)
                    break
                except queue.Full:
                    continue
            return
        try:
            self.output_queue.put_nowait(result)
        except queue.Full:
            try:
                self.output_queue.get_nowait()
                self.output_queue.task_done()
                self.dropped += 1
            except queue.Empty:
                pass
            self.output_queue.put_nowait(result)

    def _failed(self, exc):
        self.exception = exc
        logger.error("%s failed (%s)", self.name, type(exc).__name__)
        if self.on_error:
            self.on_error(str(exc))

    def _run_loop(self):
        try:
            self.on_start()
            while not self.abort.is_set():
                if self._stop_event.is_set() and (not self._drain or self.input_queue.empty()):
                    break
                try:
                    item = self.input_queue.get(timeout=0.25)
                except queue.Empty:
                    self.on_idle()
                    continue
                try:
                    if item is _STOP or (self._stop_event.is_set() and not self._drain):
                        break
                    self.emit(self.process_item(item))
                except Exception as exc:
                    self._failed(exc)
                finally:
                    self.input_queue.task_done()
        except Exception as exc:
            self._failed(exc)
        finally:
            try:
                self.on_finish(self._drain and not self.abort.is_set())
            except Exception as exc:
                self._failed(exc)
            self.is_running = False


class BackpressureStrategy:
    """Backpressure handling strategies."""

    @staticmethod
    def on_backpressure(output_queue: queue.Queue) -> str:
        """Handle backpressure: try to drain oldest and return action."""
        try:
            output_queue.get_nowait()
            return "drain_oldest"
        except queue.Empty:
            return "no_action"

    @staticmethod
    def drop_oldest(q: queue.Queue) -> Any:
        """Drop the oldest item from queue and return it (for logging)."""
        try:
            item = q.get_nowait()
            return item
        except queue.Empty:
            return None


class MemoryMonitor:
    """Memory water level monitor with periodic GC trigger."""

    def __init__(
        self,
        threshold_percent: float = 80.0,
        collection_interval: float = 60.0,
    ):
        self.threshold = threshold_percent
        self.collection_interval = collection_interval
        self.last_collection_time: float = 0.0
        self.memory_percent: float = 0.0

    def check(self) -> bool:
        """Check memory usage and trigger GC if needed.

        Returns:
            True if collection was triggered
        """
        process = psutil.Process()
        total = process.memory_percent()
        self.memory_percent = total

        if self.should_collect():
            return self._collect()

        return False

    def should_collect(self) -> bool:
        """Check if memory threshold is exceeded and not in cooldown."""
        return (
            self.memory_percent >= self.threshold
            and not self.is_in_cooldown()
        )

    def is_in_cooldown(self) -> bool:
        """Check if within cooldown period after last collection."""
        return (time.time() - self.last_collection_time) < self.collection_interval

    def _collect(self) -> bool:
        """Trigger garbage collection and cache clearing."""
        logger.info(
            f"Memory at {self.memory_percent:.1f}% (threshold: {self.threshold}%), "
            f"triggering GC..."
        )
        gc.collect()
        self.last_collection_time = time.time()
        logger.info("GC collection completed")
        return True


class ModelLifecycleManager:
    """Manages model hot-unload on idle and hot-reload on activity."""

    def __init__(
        self,
        idle_timeout: float = 300.0,  # 5 minutes
        load_func: Optional[Callable] = None,
        unload_func: Optional[Callable] = None,
    ):
        self.idle_timeout = idle_timeout
        self._load_func = load_func
        self._unload_func = unload_func
        self.model_loaded = False
        self.last_activity_time: float = time.time()
        self._lock = threading.RLock()
        self._shutdown = threading.Event()
        self._monitor = None

    def mark_activity(self):
        """Mark that there was recent activity (speech detected)."""
        self.last_activity_time = time.time()

    def idle_seconds(self) -> float:
        """Seconds since last activity."""
        return time.time() - self.last_activity_time

    def is_idle_timeout(self) -> bool:
        """Check if idle timeout has been exceeded."""
        return self.idle_seconds() > self.idle_timeout and self.model_loaded

    def load_model(self):
        """Load the model (hot-reload)."""
        with self._lock:
            if self.model_loaded:
                return
            if self._load_func:
                self._load_func()
            self.model_loaded = True
            self.last_activity_time = time.time()
            logger.info("Model loaded")

    def unload_model(self):
        """Unload the model to free memory (hot-unload)."""
        with self._lock:
            if not self.model_loaded:
                return
            if self._unload_func:
                self._unload_func()
            self.model_loaded = False
            logger.info("Model unloaded")

    def auto_manage(self):
        """Run in background: unload if idle, load if needed."""
        if self.is_idle_timeout():
            self.unload_model()

    def start_background_monitor(self, interval: float = 30.0):
        if self._monitor and self._monitor.is_alive():
            return
        self._shutdown.clear()

        def monitor():
            while not self._shutdown.wait(interval):
                self.auto_manage()

        self._monitor = threading.Thread(target=monitor, name="model-lifecycle", daemon=True)
        self._monitor.start()

    def stop_background_monitor(self):
        self._shutdown.set()
        if self._monitor:
            self._monitor.join(timeout=2)
