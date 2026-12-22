"""Stage a fresh Windows payload, leaving the build environment and wheels untouched."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import pefile

if __package__:
    from .audit_windows_bundle import is_runtime_name
else:
    from audit_windows_bundle import is_runtime_name


# These open-source wheel extensions import private, hash-suffixed Visual C++
# libraries. Undo just that wheel packaging step in our build copies.
NUMPY_CPP = "msvcp140-263139962577ecda4cd9469ca360a746.dll"
SENTENCEPIECE_CPP = "msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll"
SENTENCEPIECE_OMP = "vcomp140-f96f3a14d88d8846f31f3ab38a490304.dll"
EXTENSIONS = {
    "numpy/_core/_multiarray_umath.cp312-win_amd64.pyd": {NUMPY_CPP: "msvcp140.dll"},
    "numpy/fft/_pocketfft_umath.cp312-win_amd64.pyd": {NUMPY_CPP: "msvcp140.dll"},
    "sentencepiece/_sentencepiece.cp312-win_amd64.pyd": {
        SENTENCEPIECE_CPP: "msvcp140.dll", SENTENCEPIECE_OMP: "vcomp140.dll",
    },
}


def _imports(extension):
    with pefile.PE(str(extension), fast_load=True) as pe:
        security = pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_SECURITY"]
        if pe.OPTIONAL_HEADER.DATA_DIRECTORY[security].Size:
            raise ValueError(f"Expected unsigned upstream extension: {extension.name}")
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        return {entry.dll.decode("ascii").lower() for entry in pe.DIRECTORY_ENTRY_IMPORT}


def _use_system_imports(extension, replacements):
    before = _imports(extension)
    if not replacements.keys() <= before:
        raise ValueError(f"Unexpected wheel dependencies: {extension.name}")
    args = [sys.executable, "-m", "delvewheel", "replace-needed"]
    for old, new in replacements.items():
        args.extend(["-change", old, new])
    subprocess.run([*args, str(extension)], check=True)
    if _imports(extension) != (before - replacements.keys()) | set(replacements.values()):
        raise RuntimeError(f"Import verification failed for {extension.name}")


def stage(source: Path, destination: Path):
    """The unfiltered PyInstaller output stays under build/, never in a ZIP."""
    source = source.resolve(strict=True)
    if destination.name not in ("SimulTransOverlay", "SimulTransOverlay-Offline"):
        raise ValueError("Unrecognized Windows edition")
    exe = destination.name + ".exe"
    if not (source / exe).is_file() or (source / "_internal").exists():
        raise ValueError("Expected a flat PyInstaller onedir payload")
    if destination.exists():
        raise FileExistsError(f"Use a fresh output directory. Already exists: {destination}")
    destination.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".stage-") as tmp:
        staged = Path(tmp) / destination.name
        payload = staged / "_internal"
        def omit_runtime(directory, names):
            for name in names:
                p = Path(directory) / name
                if p.is_symlink() or p.is_junction():
                    raise ValueError(f"Unexpected build link: {name}")
            return [name for name in names if is_runtime_name(name)]
        shutil.copytree(source, payload, ignore=omit_runtime)
        if exe != "SimulTransOverlay.exe":
            (payload / exe).rename(payload / "SimulTransOverlay.exe")
        for path, changes in EXTENSIONS.items():
            _use_system_imports(payload / path, changes)
        staged.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    stage(args.source, args.destination)
