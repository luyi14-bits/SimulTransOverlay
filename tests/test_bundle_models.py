"""Offline builds must include only verified model files from the local cache."""
from dataclasses import replace
import hashlib
from pathlib import Path
import stat
from types import SimpleNamespace

import pytest

from scripts import bundle_models as bundle
from src import model_manager as asr, translation_models as translation


@pytest.fixture
def cache(tmp_path, monkeypatch):
    root = tmp_path / "模型缓存"
    target = tmp_path / "离线版"
    target.mkdir()
    monkeypatch.setenv("SIMULTRANS_MODEL_DIR", str(root))
    monkeypatch.setattr(asr.requests, "get", lambda *a, **k: pytest.fail("unexpected network"))
    tiny = root / "asr" / "faster-whisper-tiny"
    tiny.mkdir(parents=True)
    (tiny / "model.bin").write_bytes(b"tiny")
    spec = {"size": 4, "digest": hashlib.sha256(b"tiny").hexdigest()}
    monkeypatch.setattr(asr, "_MODELS", {"tiny": {"files": {"model.bin": spec}}})
    packages = {}
    for pair, package in translation.PACKAGES.items():
        path = root / "translation" / package.name / "model" / "model.bin"
        path.parent.mkdir(parents=True)
        data = package.name.encode()
        path.write_bytes(data)
        digest = hashlib.sha256(f"model/model.bin\0{len(data)}\0".encode() + data).hexdigest()
        packages[pair] = replace(package, files={"model/model.bin": len(data)}, content_sha256=digest)
    monkeypatch.setattr(translation, "PACKAGES", packages)
    return root, target


def test_pack_only_pinned_models_and_preserve_existing_destination(cache):
    root, target = cache
    (root / "user.log").write_text("private")
    (root / "asr" / "faster-whisper-tiny" / "other.bin").write_bytes(b"unexpected")
    models = bundle.install_bundle(target)
    assert models == target / "models"
    assert len([p for p in models.rglob("*") if p.is_file()]) == 4
    assert not (models / "user.log").exists()
    with pytest.raises(FileExistsError):
        bundle.install_bundle(target)
    bundle.verify_bundle(target)


@pytest.mark.parametrize("group", ["asr", "translation"])
def test_corrupt_source_rejected_before_install(cache, group):
    root, target = cache
    item = next((root / group).rglob("model.bin"))
    item.write_bytes(b"?" * item.stat().st_size)
    with pytest.raises(ValueError):
        bundle.install_bundle(target)
    assert not list(target.iterdir())


def test_reject_corrupted_copy_and_clean_staging(cache, monkeypatch):
    _, target = cache

    def corrupt(source, dest, **options):
        Path(dest).write_bytes(b"xxxx")

    monkeypatch.setattr(bundle.shutil, "copyfile", corrupt)
    with pytest.raises(ValueError):
        bundle.install_bundle(target)
    assert not list(target.iterdir())


def test_reject_extra_files_and_missing_models(cache):
    _, target = cache
    models = bundle.install_bundle(target)
    extra = models / "asr" / "config.local.yaml"
    extra.write_text("private")
    with pytest.raises(ValueError):
        bundle.verify_bundle(target)
    extra.unlink()
    next((models / "translation").rglob("model.bin")).unlink()
    with pytest.raises((OSError, ValueError)):
        bundle.verify_bundle(target)


@pytest.mark.parametrize("mode, flags", [
    (stat.S_IFLNK, 0), (stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT),
])
def test_reject_linked_source_directory(cache, monkeypatch, mode, flags):
    root, target = cache
    original = Path.lstat

    def linked(path):
        if path == root / "translation":
            return SimpleNamespace(st_mode=mode, st_file_attributes=flags)
        return original(path)

    monkeypatch.setattr(Path, "lstat", linked)
    with pytest.raises(ValueError):
        bundle.install_bundle(target)
    assert not list(target.iterdir())
