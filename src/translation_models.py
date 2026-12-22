"""Pinned, data-only Argos packages for the offline translation engine.

Source: https://github.com/argosopentech/argospm-index/blob/main/index.json
The original model README and metadata are kept with the installed weights.
"""

import hashlib
import logging
import os
import shutil
import sys
import tempfile
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import requests

from . import is_offline_bundle

logger = logging.getLogger(__name__)
Progress = Optional[Callable[[str], None]]


class TranslationModelError(RuntimeError):
    """A translation model could not be acquired, verified or initialized."""


@dataclass(frozen=True)
class Package:
    name: str
    archive_root: str
    size: int
    archive_sha256: str
    content_sha256: str
    files: dict[str, int]

    @property
    def url(self) -> str:
        return f"https://argos-net.com/v1/{self.name}.argosmodel"


PACKAGES = {
    ("en", "zh"): Package(
        "translate-en_zh-1_9", "translate-en_zh-1_9", 70_743_021,
        "433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab",
        "6837c46587bce5dc5b4356c6cb8c71f29575fc7e32e098ee4078bb582eadf9ea",
        {"metadata.json": 135, "sentencepiece.model": 806370, "README.md": 401,
         "model/shared_vocabulary.json": 1367577, "model/model.bin": 82713318,
         "model/config.json": 216},
    ),
    ("zh", "en"): Package(
        "translate-zh_en-1_9", "translate-zh_en-1_9", 74_481_402,
        "62e7af5a3a48b530e47b7b3e5c78c2de79073ecd815750d2bf3ab35b4a67da2d",
        "eb828dee5cd4cb5f7aeaee7d4dd34dd5443c0465a5fdb9bfc36ce712489197d6",
        {"metadata.json": 135, "sentencepiece.model": 804374, "README.md": 393,
         "model/shared_vocabulary.json": 1368422, "model/model.bin": 82713318,
         "model/config.json": 196},
    ),
    ("ja", "en"): Package(
        "translate-ja_en-1_1", "ja_en", 117_155_716,
        "623e3477959a815eb0a5ef53e09079ae8f1f9d3bbcd230473baf28c03fb83335",
        "d4e91d1c2af1400bfbad7394a7277ed233a241d7bc5bdc762fcf890b8468514f",
        {"metadata.json": 160, "sentencepiece.model": 787932, "README.md": 1810,
         "model/shared_vocabulary.txt": 400498, "model/model.bin": 132573333},
    ),
}


def model_dir() -> Path:
    override = os.environ.get("SIMULTRANS_MODEL_DIR")
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache")
    root = Path(override).expanduser() if override else base / "SimulTransOverlay" / "models"
    return root / "translation"


def _locations(package: Package):
    yield model_dir() / package.name
    if getattr(sys, "frozen", False) and not os.environ.get("SIMULTRANS_MODEL_DIR"):
        yield Path(sys.executable).parent / "models" / "translation" / package.name


def _verified(folder: Path, package: Package, *, full: bool = True) -> bool:
    """Check the manifest cheaply for UI readiness, hash every byte before use."""
    digest = hashlib.sha256()
    try:
        for name, size in sorted(package.files.items()):
            path = folder / name
            if not path.is_file() or path.stat().st_size != size:
                return False
            if full:
                digest.update(f"{name}\0{size}\0".encode())
                with path.open("rb") as src:
                    while block := src.read(1024 * 1024):
                        digest.update(block)
    except OSError:
        return False
    return not full or digest.hexdigest() == package.content_sha256


def is_installed(package: Package) -> bool:
    return any(_verified(folder, package, full=False) for folder in _locations(package))


def notify(progress: Progress, message: str) -> None:
    logger.info("%s", message)
    if progress:
        progress(message)


def _download(package: Package, path: Path, progress: Progress) -> None:
    digest = hashlib.sha256()
    downloaded = 0
    step = 0
    deadline = time.monotonic() + 300
    notify(progress, f"正在下载翻译模型 {package.name}（{package.size // 1_000_000} MB）")
    with requests.get(package.url, stream=True, timeout=(8, 35), allow_redirects=False,
                      headers={"User-Agent": "SimulTransOverlay/1.1"}) as response:
        if response.status_code != 200:
            raise TranslationModelError(f"翻译模型 {package.name} 下载失败，HTTP {response.status_code}")
        with path.open("xb") as dest:
            for chunk in response.iter_content(chunk_size=256 * 1024):
                if time.monotonic() > deadline:
                    raise TranslationModelError(f"翻译模型 {package.name} 下载超时，请重试")
                downloaded += len(chunk)
                if downloaded > package.size:
                    raise TranslationModelError(f"翻译模型 {package.name} 下载大小异常")
                dest.write(chunk)
                digest.update(chunk)
                percent = downloaded * 100 // package.size
                if percent >= step + 5:
                    step = percent
                    notify(progress, f"正在下载翻译模型 {package.name} {percent}%")
    if downloaded != package.size or digest.hexdigest() != package.archive_sha256:
        raise TranslationModelError(f"翻译模型 {package.name} 下载不完整或校验失败，请重试")


def _extract(archive: Path, folder: Path, package: Package) -> None:
    """Read only the pinned CT2 and tokenizer files. Never load bundled .pt data."""
    with zipfile.ZipFile(archive) as bundle:
        for filename, size in package.files.items():
            info = bundle.getinfo(f"{package.archive_root}/{filename}")
            if info.file_size != size:
                raise TranslationModelError(f"翻译模型 {package.name} 文件大小异常")
            output = folder / filename
            output.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as src, output.open("xb") as dest:
                shutil.copyfileobj(src, dest)
    if not _verified(folder, package):
        raise TranslationModelError(f"翻译模型 {package.name} 解压校验失败")


def prepare_model(package: Package, progress: Progress = None) -> Path:
    for location in _locations(package):
        if _verified(location, package):
            return location
    if is_offline_bundle():
        raise TranslationModelError(
            f"离线版翻译模型缺失或损坏（{package.name}），请重新完整解压离线包"
        )
    if os.environ.get("SIMULTRANS_OFFLINE") == "1":
        raise TranslationModelError(
            f"离线模式下缺少完整的翻译模型 {package.name}，请预装到 {model_dir()}"
        )
    root = model_dir()
    destination = root / package.name
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".partial-", dir=root) as name:
            archive = Path(name) / "package.zip"
            staged = Path(name) / "verified"
            _download(package, archive, progress)
            notify(progress, f"正在校验翻译模型 {package.name}")
            _extract(archive, staged, package)
            if destination.exists():
                if _verified(destination, package):
                    return destination
                # Never overwrite an incomplete directory that might contain user files.
                backup = root / f"{package.name}.invalid-{uuid.uuid4().hex}"
                destination.rename(backup)
                logger.warning("保留了校验未通过的模型目录 %s", backup)
            try:
                staged.rename(destination)
            except OSError:
                if not _verified(destination, package):
                    raise
            return destination
    except requests.RequestException as exc:
        raise TranslationModelError(
            f"翻译模型 {package.name} 下载失败，请检查网络后重试（{type(exc).__name__}）"
        ) from exc
    except (OSError, zipfile.BadZipFile, KeyError) as exc:
        raise TranslationModelError(
            f"无法安装翻译模型 {package.name}，请检查可用空间和目录权限（{root}）"
        ) from exc
