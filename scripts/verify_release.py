"""Exercise the onedir EXE or a freshly extracted archive with synthetic English speech."""
import argparse
from contextlib import contextmanager, nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
from socketserver import BaseRequestHandler, TCPServer
import subprocess
from threading import Event, Thread
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pefile

if __package__:
    from .audit_windows_bundle import audit_bundle
else:
    from audit_windows_bundle import audit_bundle


REQUIRED_RUNTIME = (14, 51, 36231, 0)
# SHA-256 of the six Microsoft-signed x64 14.51.36247.0 QA fixtures.
# Only the explicit developer option uses these pins. Installed versions may be newer.
TEST_RUNTIME = {
    "msvcp140.dll": "7c26614e1d733892c2deac7e245ce115504b1d80592dd0a01b08e3e5a55f89ca",
    "msvcp140_1.dll": "206c931bf90fdad8816de3b5e2ef80b2bcaa9406c89ecc05fe6fddffe251e982",
    "msvcp140_2.dll": "d50d7883f20d1dc6191768d3746f52dd9cac89c346ffaed5be1f110c2f34a838",
    "vcruntime140.dll": "d1f4225df2cd877dbf130d5668a021dce3f94118455ff5ec952061c30afc9ce7",
    "vcruntime140_1.dll": "a7146c08f89fe5b04541ab507cdb59ff7b44534d4ba3c668a426c6450a03434e",
    "vcomp140.dll": "95d4ce4a6802d1e18b5e0e1722cc30ea72ca7e033f83828f05c0b7b993fe7cbf",
}


SPEECH = """
$ErrorActionPreference = 'Stop'
$voice = New-Object -ComObject SAPI.SpVoice
$voices = $voice.GetVoices('Language=409')
if ($voices.Count -eq 0) { throw 'An en-US Windows SAPI voice is required.' }
$voice.Voice = $voices.Item(0)
$stream = New-Object -ComObject SAPI.SpFileStream
$stream.Format.Type = 18
$stream.Open((Join-Path (Get-Location) 'speech.wav'), 3, $false)
try {
    $voice.AudioOutputStream = $stream
    $null = $voice.Speak('Good morning. Welcome to our meeting. Today we are going to talk about the weather. Thank you very much.')
} finally {
    $stream.Close()
}
"""


@contextmanager
def offline_environment(work):
    """Point the program's HTTP clients at a local listener and reject any attempts."""
    attempted = Event()

    class Reject(BaseRequestHandler):
        def handle(self):
            attempted.set()

    home = work / "空用户"
    local = home / "AppData" / "Local"
    local.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("SIMULTRANS_", "HF_", "HUGGINGFACE_"))
           and not k.upper().endswith("_PROXY")}
    with TCPServer(("127.0.0.1", 0), Reject) as server:
        proxy = f"http://127.0.0.1:{server.server_address[1]}"
        env.update(QT_QPA_PLATFORM="offscreen", USERPROFILE=str(home), HOME=str(home),
                   APPDATA=str(home / "AppData" / "Roaming"), LOCALAPPDATA=str(local),
                   HF_HOME=str(home / "hf"), XDG_CACHE_HOME=str(home / "cache"),
                   HTTP_PROXY=proxy, HTTPS_PROXY=proxy, ALL_PROXY=proxy, NO_PROXY="")
        thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield env
        finally:
            server.shutdown()
            thread.join()
            if attempted.is_set():
                raise RuntimeError("Unexpected network attempt at the offline test proxy")
    if any(p.name in {"models", "model.bin", "tokenizer.json", "sentencepiece.model"}
           for p in home.rglob("*")):
        raise RuntimeError("Offline application created a user model cache")


def _system_runtime():
    """Read PE version resources independently of the .NET launcher, without loading DLLs."""
    system = Path(os.environ["SystemRoot"]) / "System32"
    versions = []
    for name in TEST_RUNTIME:
        dll = system / name
        if not dll.is_file():
            return None
        with pefile.PE(str(dll), fast_load=True) as image:
            image.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
            info = image.VS_FIXEDFILEINFO[0]
            ms, ls = info.FileVersionMS, info.FileVersionLS
            versions.append((ms >> 16, ms & 65535, ls >> 16, ls & 65535))
    return min(versions)


def _check_runtime(launcher, work, env):
    """Probe only the production launcher's documented non-interactive mode."""
    actual = _system_runtime()
    supported = actual is not None and actual >= REQUIRED_RUNTIME
    report = work / "runtime.json"
    result = subprocess.run(
        [str(launcher), "--check-runtime", "--report", str(report)],
        cwd=work, env=env, timeout=20, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if not report.is_file():
        raise RuntimeError(f"No launcher report, exit {result.returncode}")
    data = json.loads(report.read_text("utf8"))
    detected = ".".join(map(str, actual)) if actual is not None else None
    required = ".".join(map(str, REQUIRED_RUNTIME))
    if (result.returncode != (0 if supported else 2) or data.get("ok") is not supported
            or data.get("required_runtime") != required or data.get("detected_runtime") != detected
            or bool(data.get("error")) == supported):
        raise RuntimeError(f"Unexpected launcher runtime result, exit {result.returncode}, {data}")
    print(f"Launcher detected {detected}, required {required}, exit {result.returncode}", flush=True)
    return supported


def _stage_runtime(source, destination):
    """Load only pinned bytes into an audited, disposable ZIP extraction."""
    fixtures = {}
    for name, digest in TEST_RUNTIME.items():
        data = (source / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected SHA-256 for QA runtime {name}. Expected x64 14.51.36247.0.")
        fixtures[name] = data
    for name, data in fixtures.items():
        with (destination / name).open("xb") as stream:
            stream.write(data)
    print("Testing the extracted core with isolated Microsoft x64 14.51.36247.0 DLLs.", flush=True)


def _verify_models(models, work, check):
    profile = work / "english.yaml"
    profile.write_text("translation:\n  target_language: en\n", encoding="ascii")
    for source, target in (("en", "zh"), ("ja", "zh"), ("zh", "en"), ("ja", "en")):
        override = ("--config", str(profile)) if target == "en" else ()
        data = check(f"prepare-{source}-{target}", "--prepare", source, *override)
        if (data["model"], data["source"], data["target"]) != ("tiny", source, target):
            raise RuntimeError(f"Unexpected model selection {data}")
        print("Loaded", source, "→", target)

    # Only the disposable ZIP extraction may be modified. Check both model loaders.
    english, = models.glob("translation/translate-en_zh-*/model/model.bin")
    for name, path in (("asr", models / "asr/faster-whisper-tiny/model.bin"),
                       ("translation", english)):
        hidden = path.rename(work / f"removed-{name}.bin")
        try:
            check(f"missing-{name}", "--prepare", "en", missing=True)
        finally:
            hidden.rename(path)
        print("Confirmed offline rejection of missing", name, "weights")


def verify(bundle, work, cold, audio, offline_bundle=False, test_runtime_dir=None):
    if test_runtime_dir is not None and bundle.suffix.lower() != ".zip":
        raise ValueError("--test-runtime-dir only works with a ZIP")
    if offline_bundle and (cold or bundle.suffix.lower() != ".zip"):
        raise ValueError("Offline verification requires a ZIP and excludes --cold-start")
    if bundle.suffix.lower() == ".zip":
        audit_bundle(bundle)
        print("Original ZIP passed Windows runtime audit.", flush=True)
        folder = work / "解压测试"
        folder.mkdir()
        root = "SimulTransOverlay-Offline" if offline_bundle else "SimulTransOverlay"
        with ZipFile(bundle) as archive:
            if offline_bundle and any(not item.startswith(root + "/") for item in archive.namelist()):
                raise ValueError(f"Unexpected ZIP layout, expected {root}/")
            archive.extractall(folder)
        exe = folder / root / "SimulTransOverlay.exe"
    else:
        exe = bundle
    if not exe.is_file():
        raise FileNotFoundError(exe)
    if offline_bundle:
        context = offline_environment(work)
    else:
        context = nullcontext(dict(os.environ, QT_QPA_PLATFORM="offscreen"))
    with context as env:
        models = exe.parent / "models"
        core = exe.parent / "_internal" / "SimulTransOverlay.exe"
        if bundle.suffix.lower() == ".zip" or core.is_file():
            if not core.is_file():
                raise FileNotFoundError(core)
            supported = _check_runtime(exe, work, env)
            if test_runtime_dir is not None:
                _stage_runtime(test_runtime_dir, core.parent)
                exe = core
            elif not supported:
                raise RuntimeError("System runtime does not meet the launcher requirement. Core tests not run.")
        _exercise(exe, work, cold, audio, offline_bundle, env, models)
    if offline_bundle:
        print("No HTTP proxy attempts or user model cache writes.")


def _exercise(exe, work, cold, audio, offline_bundle, env, models):
    base = [str(exe)]
    if not offline_bundle:
        (work / "profile.yaml").write_text("{}", encoding="ascii")
        base.extend(["--config", "profile.yaml"])

    def check(name, *options, missing=False):
        report = work / f"{name}.json"
        result = subprocess.run(
            [*base, "--report", str(report), *options],
            cwd=work, env=env, timeout=60 if offline_bundle else 480,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if not report.exists():
            raise RuntimeError(f"{name} missing report, exit {result.returncode}")
        data = json.loads(report.read_text("utf8"))
        if missing:
            if result.returncode != 1 or data.get("ok") is not False or "离线" not in data.get("error", ""):
                raise RuntimeError(f"{name} expected an offline model error, got {data}")
        elif result.returncode or not data.get("ok"):
            raise RuntimeError(f"{name} failed, {data.get('error')}")
        return data

    if cold:
        env.update(SIMULTRANS_MODEL_DIR=str(work / "全新模型缓存"), SIMULTRANS_OFFLINE="0")
        print(check("download", "--prepare", "en"), flush=True)
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SPEECH],
                   cwd=work, check=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    # The portable build must work on first run without flags, settings or preloading.
    flags = () if offline_bundle else ("--offline",)
    data = check("replay", *flags, "--input", "speech.wav", "--verify-overlay")
    captions = data["captions"]
    if not captions or data["overlay_text"] != captions[-1]["text"] or data["metrics"]["dropped_frames"]:
        raise RuntimeError("Missing or mismatched subtitle")
    for caption in captions:
        if not (caption["translated"] and caption["language"] == "en"
                and re.search(r"[\u4e00-\u9fff]", caption["text"])):
            raise RuntimeError(f"Unexpected translation {caption}")
        print(caption["source"], "→", caption["text"])
    print(data["metrics"]["processed_chunks"], "blocks,", len(captions), "captions, no dropped blocks.")
    if offline_bundle:
        _verify_models(models, work, check)
    if audio:
        print(check("loopback", "--check-audio"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="trusted local EXE or ZIP produced by build_release.ps1")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cold-start", action="store_true", help="download tiny + en→zh into a fresh temporary directory")
    mode.add_argument("--offline-bundle", action="store_true", help="verify a self-contained offline ZIP in isolation")
    parser.add_argument("--check-audio", action="store_true", help="also verify hardware loopback frame counts")
    parser.add_argument("--test-runtime-dir", type=Path, metavar="DIRECTORY",
                        help="developer QA only, stage pinned x64 14.51.36247.0 DLLs in a temporary ZIP extraction")
    args = parser.parse_args()
    if args.test_runtime_dir is not None and args.bundle.suffix.lower() != ".zip":
        parser.error("--test-runtime-dir requires a ZIP")
    with TemporaryDirectory(prefix="SimulTrans-qa-") as temp:
        verify(args.bundle.resolve(), Path(temp), args.cold_start, args.check_audio, args.offline_bundle,
               args.test_runtime_dir)
