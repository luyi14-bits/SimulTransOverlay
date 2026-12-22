"""Pinned, verified CTranslate2 Whisper snapshots. No model code or credentials."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time

import requests

from . import is_offline_bundle


def data_dir() -> Path:
    name = "SimulTransOverlay-Offline" if is_offline_bundle() else "SimulTransOverlay"
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / name


def model_root() -> Path:
    return Path(os.environ.get("SIMULTRANS_MODEL_DIR") or data_dir() / "models")


_MODELS = json.loads(Path(__file__).with_name("asr_models.json").read_text("utf8"))
_LOCK = threading.Lock()


def _verified(path, spec):
    if not path.is_file() or path.stat().st_size != spec["size"]:
        return False
    digest = spec["digest"]
    if len(digest) == 64:
        check = hashlib.sha256()
    else:
        # Git blob IDs in the pinned snapshot include the object header.
        check = hashlib.sha1(f"blob {spec['size']}\0".encode(), usedforsecurity=False)
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            check.update(block)
    return check.hexdigest() == digest


def _fetch(path, url, spec, progress):
    for attempt in range(3):
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
                tmp = Path(file.name)
                with requests.get(url, stream=True, timeout=(10, 60)) as response:
                    response.raise_for_status()
                    for block in response.iter_content(256 * 1024):
                        if file.tell() + len(block) > spec["size"]:
                            raise ValueError("模型文件超过预期大小")
                        file.write(block)
                        progress(file.tell())
            if not _verified(tmp, spec):
                raise ValueError("模型校验未通过")
            os.replace(tmp, path)
            return
        except (requests.RequestException, ValueError) as exc:
            if attempt == 2:
                detail = type(exc).__name__
                if isinstance(exc, requests.HTTPError) and exc.response is not None:
                    detail = f"HTTP {exc.response.status_code}"
                elif isinstance(exc, ValueError) and not isinstance(exc, requests.RequestException):
                    detail = str(exc)
                raise RuntimeError(f"语音模型 {path.name} 下载或校验失败（{detail}），请检查网络后重试") from exc
            time.sleep(attempt + 1)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)


class ModelManager:
    """Download only data files for an explicitly supported model size."""

    def __init__(self, model_dir=None):
        self.model_dir = Path(model_dir) if model_dir else model_root() / "asr"

    @staticmethod
    def _size(name):
        size = name.removeprefix("faster-whisper-")
        if size not in _MODELS:
            raise ValueError(f"未知语音模型 {name}")
        return size

    def get_model_path(self, model_id):
        return self.model_dir / ("faster-whisper-" + self._size(model_id))

    def is_downloaded(self, model_id):
        path = self.get_model_path(model_id)
        return all(_verified(path / name, spec)
                   for name, spec in _MODELS[self._size(model_id)]["files"].items())

    def download(self, model_id, progress_callback=None):
        size = self._size(model_id)
        info = _MODELS[size]
        folder = self.get_model_path(size)
        total = sum(f["size"] for f in info["files"].values())
        with _LOCK:
            if not is_offline_bundle():
                folder.mkdir(parents=True, exist_ok=True)
            done = 0
            for name, spec in info["files"].items():
                path = folder / name
                if not _verified(path, spec):
                    if is_offline_bundle():
                        raise RuntimeError(f"离线版语音模型缺失或损坏（{size}/{name}），请重新完整解压离线包")
                    if os.environ.get("SIMULTRANS_OFFLINE") == "1":
                        raise RuntimeError(f"离线模式下缺少有效语音模型文件 {size}/{name}")
                    if shutil.disk_usage(folder).free < spec["size"]:
                        raise RuntimeError("磁盘空间不足，无法下载语音模型")
                    url = f"https://huggingface.co/{info['repo']}/resolve/{info['revision']}/{name}"

                    def report(count):
                        if progress_callback:
                            progress_callback(done + count, total)
                    _fetch(path, url, spec, report)
                done += spec["size"]
            return True

    def list_cached_models(self):
        return [f"faster-whisper-{name}" for name in _MODELS if self.is_downloaded(name)]

    def estimate_size(self, model_id):
        files = _MODELS[self._size(model_id)]["files"]
        return sum(s["size"] for s in files.values()) // (1024 * 1024)

    def total_cache_size_mb(self):
        return sum(p.stat().st_size for p in self.model_dir.rglob("*") if p.is_file()) / (1024 * 1024)

    def clear_cache(self, model_id=None):
        if is_offline_bundle():
            raise RuntimeError("无法删除离线版内置语音模型")
        # Remove only known cache entries. Never recursively delete a user-selected folder.
        with _LOCK:
            for name in ([self._size(model_id)] if model_id else _MODELS):
                root = self.get_model_path(name)
                if root.is_symlink() or getattr(root, "is_junction", lambda: False)():
                    raise ValueError("拒绝通过链接清理模型目录")
                for file in _MODELS[name]["files"]:
                    (root / file).unlink(missing_ok=True)
