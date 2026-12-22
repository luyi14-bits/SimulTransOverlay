"""Check both release formats and exercise real PE version and import tables on Windows."""
from pathlib import Path
import stat
import sys
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

from scripts.audit_windows_bundle import audit_bundle, is_runtime_name


@pytest.mark.parametrize("name", [
    "PySide6/MSVCP140_2.dll", r"shiboken6\VCRUNTIME140_1.DLL", "msvcp140_atomic_wait.dll",
    "msvcp140-263139962577ecda4cd9469ca360a746.dll",
    "vcomp140-f96f3a14d88d8846f31f3ab38a490304.dll", "ucrtbase.dll",
    "api-ms-win-core-timezone-l1-1-0.dll", "api-ms-win-crt-math-l1-1-0.dll",
    "VC_redist.x64.exe", "vcredist_x86.exe", "vc_runtimeMinimum_x64.msi",
    "Microsoft.VCLibs.x64.14.00.Desktop.appx",
])
def test_runtime_names(name):
    assert is_runtime_name(name)


@pytest.mark.parametrize("name", [
    "onnxruntime.dll", "onnxruntime_providers_shared.dll", "python312.dll",
    "vcruntime140.dll.txt", "VC-runtime-notices.md", "libiomp5md.dll",
])
def test_non_runtime_names(name):
    assert not is_runtime_name(name)


def both(tmp_path, name, data):
    directory = tmp_path / "应用"
    directory.mkdir()
    (directory / name).write_bytes(data)
    archive = tmp_path / "release.zip"
    with ZipFile(archive, "w") as z:
        z.writestr("app/" + name, data)
    return directory, archive


def test_installer_rejected_without_extracting_or_running(tmp_path):
    for bundle in both(tmp_path, "VC_redist.x64.exe", b"fixture"):
        with pytest.raises(ValueError, match="VC_redist"):
            audit_bundle(bundle)


def test_plain_data_is_not_an_import(tmp_path):
    for bundle in both(tmp_path, "README.md", b"May use MSVCP140.dll from System32"):
        audit_bundle(bundle)


def test_invalid_pe_fails_closed(tmp_path):
    for bundle in both(tmp_path, "broken.bin", b"MZnot-a-pe"):
        with pytest.raises(ValueError, match="broken.bin"):
            audit_bundle(bundle)


def test_reject_links_not_targets(tmp_path, monkeypatch):
    link = tmp_path / "alias"
    link.mkdir()
    original = Path.lstat

    def linked(path):
        if path == link:
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return original(path)

    monkeypatch.setattr(Path, "lstat", linked)
    with pytest.raises(ValueError, match="alias"):
        audit_bundle(tmp_path)

    archive = tmp_path / "links.zip"
    entry = ZipInfo("alias")
    entry.external_attr = stat.S_IFLNK << 16
    with ZipFile(archive, "w") as z:
        z.writestr(entry, "target.dll")
    with pytest.raises(ValueError, match="alias"):
        audit_bundle(archive)


@pytest.mark.skipif(sys.platform != "win32", reason="requires installed Windows wheels")
@pytest.mark.parametrize("source,expected", [
    ("PySide6/msvcp140.dll", "msvcp140"),
    ("onnxruntime/capi/onnxruntime_providers_shared.dll", None),
    ("numpy/_core/_multiarray_umath*.pyd", "msvcp140-"),
    ("sentencepiece/_sentencepiece*.pyd", "vcomp140-"),
])
def test_renamed_pe_and_real_imports(tmp_path, source, expected):
    root = Path(sys.prefix) / "Lib" / "site-packages"
    pe = next(root.glob(source))
    for bundle in both(tmp_path, "renamed.dat", pe.read_bytes()):
        if expected:
            with pytest.raises(ValueError, match=expected):
                audit_bundle(bundle)
        else:
            audit_bundle(bundle)
