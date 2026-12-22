"""Exercise the onedir EXE or a freshly extracted archive with synthetic English speech."""
import argparse
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path
import re
from socketserver import BaseRequestHandler, TCPServer
import subprocess
from threading import Event, Thread
from tempfile import TemporaryDirectory
from zipfile import ZipFile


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


def _verify_models(exe, work, check):
    profile = work / "english.yaml"
    profile.write_text("translation:\n  target_language: en\n", encoding="ascii")
    for source, target in (("en", "zh"), ("ja", "zh"), ("zh", "en"), ("ja", "en")):
        override = ("--config", str(profile)) if target == "en" else ()
        data = check(f"prepare-{source}-{target}", "--prepare", source, *override)
        if (data["model"], data["source"], data["target"]) != ("tiny", source, target):
            raise RuntimeError(f"Unexpected model selection {data}")
        print("Loaded", source, "→", target)

    # Only the disposable ZIP extraction may be modified. Check both model loaders.
    models = exe.parent / "models"
    english, = models.glob("translation/translate-en_zh-*/model/model.bin")
    for name, path in (("asr", models / "asr/faster-whisper-tiny/model.bin"),
                       ("translation", english)):
        hidden = path.rename(work / f"removed-{name}.bin")
        try:
            check(f"missing-{name}", "--prepare", "en", missing=True)
        finally:
            hidden.rename(path)
        print("Confirmed offline rejection of missing", name, "weights")


def verify(bundle, work, cold, audio, offline_bundle=False):
    if offline_bundle and (cold or bundle.suffix.lower() != ".zip"):
        raise ValueError("Offline verification requires a ZIP and excludes --cold-start")
    if bundle.suffix.lower() == ".zip":
        folder = work / "解压测试"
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
        _exercise(exe, work, cold, audio, offline_bundle, env)
    if offline_bundle:
        print("No HTTP proxy attempts or user model cache writes.")


def _exercise(exe, work, cold, audio, offline_bundle, env):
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
        _verify_models(exe, work, check)
    if audio:
        print(check("loopback", "--check-audio"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="trusted local EXE or ZIP produced by build_release.ps1")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cold-start", action="store_true", help="download tiny + en→zh into a fresh temporary directory")
    mode.add_argument("--offline-bundle", action="store_true", help="verify a self-contained offline ZIP in isolation")
    parser.add_argument("--check-audio", action="store_true", help="also verify hardware loopback frame counts")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="SimulTrans-qa-") as temp:
        verify(args.bundle.resolve(), Path(temp), args.cold_start, args.check_audio, args.offline_bundle)
