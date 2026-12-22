"""Create and verify a Windows onedir archive. Never include user model caches."""
import hashlib
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile


def package(folder: Path, version: str) -> Path:
    folder = folder.resolve(strict=True)
    required = {"SimulTransOverlay.exe", "_internal", "LICENSE", "README.md",
                "THIRD-PARTY-LICENSES.md", "third-party"}
    if {p.name for p in folder.iterdir()} != required:
        raise RuntimeError("Unexpected onedir contents. Build from a clean checkout.")
    path = folder.parent / f"SimulTransOverlay-{version}-Windows-x64.zip"
    temporary = path.with_suffix(".zip.tmp")
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=3) as output:
            for item in sorted(folder.rglob("*")):
                if item.is_file():
                    if item.name in ("config.yaml", "model.bin") or item.suffix in (".wav", ".log"):
                        raise RuntimeError(f"Unexpected local file {item.name}")
                    output.write(item, item.relative_to(folder.parent))
        with ZipFile(temporary) as check:
            failure = check.testzip()
            if failure is not None:
                raise RuntimeError(f"Corrupted archive entry {failure}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    path.with_suffix(".zip.sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return path


if __name__ == "__main__":
    print(package(Path(sys.argv[1]), sys.argv[2]))
