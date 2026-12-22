"""Stage the four pinned models for an offline Windows build without downloading."""
import argparse
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import model_manager as asr, translation_models as translation

_TINY = Path("asr", "faster-whisper-tiny")


def _files():
    yield from (_TINY / name for name in asr._MODELS["tiny"]["files"])
    for package in translation.PACKAGES.values():
        for name in package.files:
            yield Path("translation", package.name, name)


def _check_entry(path: Path, *, directory: bool):
    info = path.lstat()
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if reparse or not expected(info.st_mode):
        raise ValueError(f"Unexpected file type or link in model paths: {path}")


def _verify(root: Path, *, exact: bool):
    files = set(_files())
    directories = {p for file in files for p in file.parents}
    # Check parents before reading children, including Windows directory junctions.
    for relative in sorted(directories, key=lambda p: len(p.parts)):
        directory = root / relative
        _check_entry(directory, directory=True)
        if exact:
            allowed = {p.name for p in files | directories if p.parent == relative}
            for entry in directory.iterdir():
                if entry.name not in allowed:
                    raise ValueError(f"Unlisted model entry: {entry}")
    for relative in files:
        _check_entry(root / relative, directory=False)
    for name, spec in asr._MODELS["tiny"]["files"].items():
        if not asr._verified(root / _TINY / name, spec):
            raise ValueError(f"Invalid Whisper tiny file: {name}")
    for package in translation.PACKAGES.values():
        if not translation._verified(root / "translation" / package.name, package):
            raise ValueError(f"Invalid translation package: {package.name}")


def verify_bundle(folder: Path) -> None:
    """Verify the entire models tree beside the executable, rejecting extras."""
    _check_entry(folder, directory=True)
    _verify(folder / "models", exact=True)


def install_bundle(folder: Path) -> Path:
    """Install only into a fresh onedir build. Never modify a cache or existing bundle."""
    _check_entry(folder, directory=True)
    destination = folder / "models"
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    source = asr.model_root()
    _verify(source, exact=False)
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=folder) as temp:
        staged = Path(temp) / "models"
        for relative in _files():
            target = staged / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / relative, target, follow_symlinks=False)
        verify_bundle(Path(temp))
        staged.rename(destination)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="fresh directory containing the EXE")
    print(install_bundle(parser.parse_args().folder))
