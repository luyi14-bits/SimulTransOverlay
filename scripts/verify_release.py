"""Exercise the onedir EXE or a freshly extracted archive with synthetic English speech."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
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


def verify(bundle, work, cold, audio):
    if bundle.suffix.lower() == ".zip":
        folder = work / "解压测试"
        with ZipFile(bundle) as archive:
            archive.extractall(folder)
        exe = folder / "SimulTransOverlay" / "SimulTransOverlay.exe"
    else:
        exe = bundle
    if not exe.is_file():
        raise FileNotFoundError(exe)
    (work / "profile.yaml").write_text("{}", encoding="ascii")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")

    def check(name, *options):
        report = work / f"{name}.json"
        result = subprocess.run(
            [str(exe), "--config", "profile.yaml", "--report", str(report), *options],
            cwd=work, env=env, timeout=480, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if not report.exists():
            raise RuntimeError(f"{name} missing report, exit {result.returncode}")
        data = json.loads(report.read_text("utf8"))
        if result.returncode or not data.get("ok"):
            raise RuntimeError(f"{name} failed, {data.get('error')}")
        return data

    if cold:
        env.update(SIMULTRANS_MODEL_DIR=str(work / "全新模型缓存"), SIMULTRANS_OFFLINE="0")
        print(check("download", "--prepare", "en"), flush=True)
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SPEECH],
                   cwd=work, check=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    data = check("replay", "--offline", "--input", "speech.wav", "--verify-overlay")
    captions = data["captions"]
    if not captions or data["overlay_text"] != captions[-1]["text"] or data["metrics"]["dropped_frames"]:
        raise RuntimeError("Missing or mismatched subtitle")
    for caption in captions:
        if not (caption["translated"] and caption["language"] == "en"
                and re.search(r"[\u4e00-\u9fff]", caption["text"])):
            raise RuntimeError(f"Unexpected translation {caption}")
        print(caption["source"], "→", caption["text"])
    print(data["metrics"]["processed_chunks"], "blocks,", len(captions), "captions, no dropped blocks.")
    if audio:
        print(check("loopback", "--check-audio"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="trusted local EXE or ZIP produced by build_release.ps1")
    parser.add_argument("--cold-start", action="store_true", help="download tiny + en→zh into a fresh temporary directory")
    parser.add_argument("--check-audio", action="store_true", help="also verify hardware loopback frame counts")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="SimulTrans-qa-") as temp:
        verify(args.bundle.resolve(), Path(temp), args.cold_start, args.check_audio)
