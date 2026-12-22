"""Collect installed runtime notices offline for a Windows onedir build."""

import argparse
import hashlib
import json
import platform
import re
import sys
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
NOTICE = re.compile(
    r"^(?:licen[sc]es?|licenseref|copying|notice|third[-_]?party[-_]?notices?|authors)"
    r"(?:$|[-_.])", re.IGNORECASE
)


def runtime_packages():
    """Follow active dependency markers, including requested extras."""
    pending = [
        Requirement(line)
        for raw in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if (line := raw.partition("#")[0].strip())
    ]
    packages = {}
    visited = set()
    while pending:
        req = pending.pop()
        if req.marker and not req.marker.evaluate():
            continue
        name = canonicalize_name(req.name)
        dist = metadata.distribution(name)
        if not req.specifier.contains(dist.version, prereleases=True):
            raise RuntimeError(f"Installed {name}=={dist.version} does not satisfy {req}")
        packages[name] = dist
        for extra in req.extras | {""}:
            if (name, extra) in visited:
                continue
            visited.add((name, extra))
            for spec in dist.requires or ():
                dep = Requirement(spec)
                if dep.marker and not dep.marker.evaluate({"extra": extra}):
                    continue
                # The parent marker has already been evaluated in its own context.
                dep.marker = None
                pending.append(dep)
    return packages


def save_notice(source, destination, relative, *, expected=None):
    target = destination / relative
    if not target.resolve().is_relative_to(destination):
        raise ValueError(f"Invalid destination for {relative}")
    data = source.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if expected is not None and digest != expected:
        raise ValueError(f"Notice SHA-256 mismatch for {relative}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {"path": relative.as_posix(), "sha256": digest}


def add_upstream_notices(inventory, destination):
    """Attach only the verified license files for this exact dependency version."""
    directory = Path(__file__).resolve().parent / "third_party_notices"
    sources = json.loads((directory / "sources.json").read_text(encoding="utf-8"))
    components = {canonicalize_name(item["name"]): item for item in inventory}
    mismatches = set()
    for record in sources:
        matches = []
        for name in record["packages"]:
            item = components.get(name)
            if item is None:
                continue
            if item["version"] == record["version"]:
                matches.append(item)
            else:
                mismatches.add(f"{name}=={item['version']}")
        if not matches:
            continue
        filename = record["file"]
        source = (directory / filename).resolve()
        if source.parent != directory or source.suffix != ".txt":
            raise ValueError(f"Invalid upstream license path: {filename}")
        notice = save_notice(
            source, destination, Path("upstream") / filename, expected=record["sha256"]
        )
        notice["url"] = record["url"]
        for item in matches:
            item["notices"].append(notice)
    if mismatches:
        print("Skipped upstream notices for unmatched versions:", ", ".join(sorted(mismatches)))


def collect(destination):
    packages = runtime_packages()
    # The executable includes the PyInstaller bootloader, not its entire build toolchain.
    packages["pyinstaller"] = metadata.distribution("pyinstaller")
    destination = destination.resolve()
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    inventory = [{
        "name": "CPython",
        "version": platform.python_version(),
        "notices": [save_notice(python_license, destination, Path("cpython/LICENSE.txt"))],
    }]
    for name, dist in sorted(packages.items()):
        files = []
        base = Path(dist.locate_file("")).resolve()
        for entry in sorted(dist.files or ()):
            if entry.is_absolute() or ".." in entry.parts or entry.suffix in {".py", ".pyc"}:
                continue
            if not NOTICE.match(entry.name) and not any(
                part.endswith(".dist-info") and entry.parts[i + 1:i + 2] == ("licenses",)
                for i, part in enumerate(entry.parts)
            ):
                continue
            source = Path(dist.locate_file(entry)).resolve()
            if not source.is_relative_to(base) or not source.is_file():
                continue
            files.append(save_notice(source, destination, Path(name) / entry))
        info = dist.metadata
        label = info.get("License-Expression") or info.get("License") or ""
        if not label or len(label) > 200:
            label = " / ".join(
                classifier.split(" :: ")[-1] for classifier in info.get_all("Classifier", ())
                if classifier.startswith("License :: ")
            )
        inventory.append({
            "name": dist.name, "version": dist.version,
            "license_metadata": label or None, "notices": files,
        })

    add_upstream_notices(inventory, destination)
    (destination / "inventory.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    save_notice(ROOT / "THIRD-PARTY-LICENSES.md", destination, Path("README.md"))
    missing = [item["name"] for item in inventory if not item["notices"]]
    print(f"Inventoried {len(inventory)} components in {destination}")
    if missing:
        print("No matching notice files found:", ", ".join(missing))
    print("Review native libraries, bundled models and Qt terms before redistribution.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="Output directory for notices and inventory.json")
    collect(parser.parse_args().destination)
