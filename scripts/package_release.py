"""Build the standard package or an offline archive with verified, allowlisted models."""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

if __package__:
    from .audit_windows_bundle import audit_bundle
else:
    from audit_windows_bundle import audit_bundle


def package(folder: Path, version: str, *, offline: bool = False) -> Path:
    folder = folder.resolve(strict=True)
    required = {"SimulTransOverlay.exe", "_internal", "LICENSE", "README.md",
                "THIRD-PARTY-LICENSES.md", "third-party"}
    if offline:
        if __package__:
            from .bundle_models import verify_bundle
        else:
            from bundle_models import verify_bundle
        required.add("models")
        verify_bundle(folder)
    if {p.name for p in folder.iterdir()} != required:
        raise RuntimeError("Unexpected onedir contents. Build from a clean checkout.")
    edition = "-Offline" if offline else ""
    root = "SimulTransOverlay" + edition
    if folder.name != root:
        raise RuntimeError(f"Expected the {root} build directory")
    path = folder.parent / f"SimulTransOverlay-{version}-Windows-x64{edition}.zip"
    temporary = path.with_suffix(".zip.tmp")
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=3) as output:
            for item in sorted(folder.rglob("*")):
                if item.is_symlink() or item.is_junction():
                    raise RuntimeError(f"Unexpected link {item.name}")
                if item.is_file():
                    in_bundle = offline and item.is_relative_to(folder / "models")
                    if (item.name == "config.yaml" or item.suffix in (".wav", ".log", ".argosmodel")
                            or (item.name == "model.bin" and not in_bundle)):
                        raise RuntimeError(f"Unexpected local file {item.name}")
                    output.write(item, item.relative_to(folder.parent))
        with ZipFile(temporary) as check:
            failure = check.testzip()
            if failure is not None:
                raise RuntimeError(f"Corrupted archive entry {failure}")
        # Verify the final bytes, including both editions and any renamed DLLs.
        audit_bundle(temporary)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    path.with_suffix(".zip.sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("version")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    print(package(args.folder, args.version, offline=args.offline))
