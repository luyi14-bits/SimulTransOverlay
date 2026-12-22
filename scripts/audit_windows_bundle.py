"""Read-only check for Microsoft runtimes in a Windows onedir build or ZIP."""
import argparse
from pathlib import Path
import re
import stat
from zipfile import ZipFile

import pefile


# CPython/Qt use standard names, while delvewheel may append a digest and
# change the importing extension to require that particular local copy.
_CRT = re.compile(
    r"(?:(?:msvc[prm]|vcruntime|vccorlib|vcomp|concrt|vcamp|mfcm?|atl)\d+[a-z0-9_]*"
    r"|msvcrtd?|ucrtbased?|(?:api|ext)-ms-win-[\w-]+)(?:-[0-9a-f]{8,64})?\.dll"
)
_INSTALLER = re.compile(
    r"(?:(?:vc[._-]?redist|vc[._-]?runtime(?:minimum|additional)?|microsoft\.vclibs)"
    r"[\w. -]*|windows[\w.-]*-kb2999226[\w.-]*)\.(?:exe|msi|msu|cab|appx|msix|appxbundle)"
)
_HASH = re.compile(r"-[0-9a-f]{8,64}\.dll$")
_DIRECTORIES = [pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_" + name]
                for name in ("RESOURCE", "IMPORT", "DELAY_IMPORT")]


def is_runtime_name(name: str) -> bool:
    """Match runtime payloads, including Windows paths supplied on other hosts."""
    leaf = name.replace("\\", "/").rsplit("/", 1)[-1].rstrip(". ").casefold()
    return bool(_CRT.fullmatch(leaf) or _INSTALLER.fullmatch(leaf))


def _pe_issues(data: bytes):
    with pefile.PE(data=data, fast_load=True) as pe:
        pe.parse_data_directories(directories=list(_DIRECTORIES))
        for group in getattr(pe, "FileInfo", ()):
            for info in group:
                for table in getattr(info, "StringTable", ()):
                    for key, raw in table.entries.items():
                        value = raw.decode("utf-8", "replace").strip("\x00 ").casefold()
                        if key.lower() in (b"originalfilename", b"internalname"):
                            if value == "apisetstub" or is_runtime_name(value):
                                yield f"runtime metadata {value}"
                        if key.lower() in (b"productname", b"filedescription"):
                            if "visual c++" in value and "redistributable" in value:
                                yield f"installer metadata {value}"
        for kind in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
            for entry in getattr(pe, kind, ()):
                dll = entry.dll.decode("ascii", "replace").casefold()
                # System imports are expected. Hashed names cannot resolve in System32.
                if is_runtime_name(dll) and _HASH.search(dll):
                    yield f"private runtime import {dll}"


def _inspect(name, stream, issues):
    if is_runtime_name(name):
        issues.append(f"{name}: bundled Microsoft runtime or installer")
    elif stream.read(2) == b"MZ":
        # Scan PE resources even for renamed files with a non-executable suffix.
        try:
            for issue in sorted(set(_pe_issues(b"MZ" + stream.read()))):
                issues.append(f"{name}: {issue}")
        except pefile.PEFormatError as error:
            raise ValueError(f"Cannot inspect PE {name}: {error}") from error


def _mode(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Unexpected link: {path}")
    return info.st_mode


def _walk(folder):
    for path in folder.iterdir():
        mode = _mode(path)
        if stat.S_ISDIR(mode):
            yield from _walk(path)
        elif stat.S_ISREG(mode):
            yield path
        else:
            raise ValueError(f"Unexpected file type: {path}")


def audit_bundle(path: Path) -> None:
    """Reject redistributed runtime files and unresolved private runtime imports."""
    path = Path(path)
    issues = []
    mode = _mode(path)
    if stat.S_ISDIR(mode):
        for item in _walk(path):
            with item.open("rb") as stream:
                _inspect(item.relative_to(path).as_posix(), stream, issues)
    elif stat.S_ISREG(mode):
        with ZipFile(path) as archive:
            for entry in archive.infolist():
                if stat.S_ISLNK(entry.external_attr >> 16):
                    raise ValueError(f"Unexpected ZIP link: {entry.filename}")
                if not entry.is_dir():
                    with archive.open(entry) as stream:
                        _inspect(entry.filename, stream, issues)
    else:
        raise ValueError(f"Expected a build directory or ZIP: {path}")
    if issues:
        raise ValueError(f"Windows runtime audit failed ({len(issues)} issues)\n" + "\n".join(issues))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    try:
        audit_bundle(args.bundle)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Windows runtime audit passed: {args.bundle}")
