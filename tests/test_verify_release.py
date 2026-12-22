"""Self-check the offline release verifier independently of local model caches."""
import hashlib
import json
from pathlib import Path
import socket
from types import SimpleNamespace
from urllib.parse import urlparse
from zipfile import ZipFile

import pytest

from scripts import verify_release as verifier


def test_offline_probe_detects_a_connection_and_discards_inherited_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("SIMULTRANS_MODEL_DIR", str(tmp_path / "real-user"))
    monkeypatch.setenv("SIMULTRANS_OFFLINE", "1")
    monkeypatch.setenv("NO_PROXY", "*")
    with pytest.raises(RuntimeError, match="proxy"):
        with verifier.offline_environment(tmp_path) as env:
            assert "SIMULTRANS_MODEL_DIR" not in env and "SIMULTRANS_OFFLINE" not in env
            assert not env.get("NO_PROXY")
            assert Path(env["LOCALAPPDATA"]).is_relative_to(tmp_path)
            proxy = urlparse(env["HTTPS_PROXY"])
            assert proxy.hostname == "127.0.0.1"
            with socket.create_connection((proxy.hostname, proxy.port), timeout=3) as conn:
                assert conn.recv(1) == b""


def test_offline_probe_detects_writes_to_user_model_cache(tmp_path):
    with pytest.raises(RuntimeError, match="cache"):
        with verifier.offline_environment(tmp_path) as env:
            cache = Path(env["LOCALAPPDATA"]) / "SimulTransOverlay" / "models"
            cache.mkdir(parents=True, exist_ok=True)
            (cache / "model.bin").write_bytes(b"test")


def test_offline_probe_never_renames_installed_files(tmp_path):
    exe = tmp_path / "SimulTransOverlay.exe"
    exe.write_bytes(b"test")
    with pytest.raises(ValueError, match="ZIP"):
        verifier.verify(exe, tmp_path, False, False, offline_bundle=True)


@pytest.mark.parametrize("inject", [False, True])
def test_portable_probe_uses_default_profile_and_exercises_all_routes(tmp_path, monkeypatch, inject):
    runtime = tmp_path / "qa"
    runtime.mkdir()
    verified = {name: hashlib.sha256(name.encode()).hexdigest() for name in verifier.TEST_RUNTIME}
    monkeypatch.setattr(verifier, "TEST_RUNTIME", verified)
    for name in [*verified, "extra.dll"]:
        (runtime / name).write_bytes(name.encode())
    detected = (14, 30, 30708, 0) if inject else (14, 51, 36247, 0)
    monkeypatch.setattr(verifier, "_system_runtime", lambda: detected)
    archive = tmp_path / "fixture.zip"
    root = "SimulTransOverlay-Offline/"
    files = ("models/asr/faster-whisper-tiny/model.bin",
             "models/translation/translate-en_zh-1_9/model/model.bin")
    with ZipFile(archive, "w") as z:
        z.writestr(root + "SimulTransOverlay.exe", b"fixture")
        z.writestr(root + "_internal/SimulTransOverlay.exe", b"fixture")
        for name in files:
            z.writestr(root + name, b"model")
    calls = []

    def run(command, **kw):
        if command[0] == "powershell.exe":
            return
        report = Path(command[command.index("--report") + 1])
        folder = Path(command[0]).parent
        expected = tmp_path / "解压测试" / root
        if "--check-runtime" in command:
            assert folder == expected and not list((expected / "_internal").glob("*.dll"))
            report.write_text(json.dumps(dict(ok=not inject, detected_runtime=".".join(map(str, detected)),
                                              required_runtime="14.51.36231.0", error="old" if inject else None)))
            return SimpleNamespace(returncode=2 if inject else 0)
        assert folder == (expected / "_internal" if inject else expected)
        assert {p.name for p in (expected / "_internal").glob("*.dll")} == (set(verified) if inject else set())
        assert "--offline" not in command
        assert "SIMULTRANS_MODEL_DIR" not in kw["env"]
        if "--input" in command:
            assert "--config" not in command and not calls and "--verify-overlay" in command
            data = dict(ok=True, captions=[dict(text="早安", language="en", source="Hello", translated=True)],
                        overlay_text="早安", metrics=dict(dropped_frames=0, processed_chunks=2))
        elif not all((expected / file).is_file() for file in files):
            data = dict(ok=False, error="离线模式下缺少模型")
        else:
            source = command[command.index("--prepare") + 1]
            target = "en" if "--config" in command else "zh"
            data = dict(ok=True, model="tiny", source=source, target=target)
        calls.append(data)
        report.write_text(json.dumps(data), encoding="utf8")
        return SimpleNamespace(returncode=0 if data["ok"] else 1)

    monkeypatch.setattr(verifier.subprocess, "run", run)
    verifier.verify(archive, tmp_path, False, False, offline_bundle=True,
                    test_runtime_dir=runtime if inject else None)
    with ZipFile(archive) as z:
        assert not any(name.endswith(".dll") for name in z.namelist())
    assert {(item["source"], item["target"]) for item in calls if "target" in item} == {
        ("en", "zh"), ("ja", "zh"), ("zh", "en"), ("ja", "en")}
    assert len([item for item in calls if not item["ok"]]) == 2
    assert all((tmp_path / "解压测试" / root / file).is_file() for file in files)


def test_developer_runtime_only_accepted_with_zip(tmp_path):
    with pytest.raises(ValueError, match="ZIP"):
        verifier.verify(tmp_path / "app.exe", tmp_path, False, False, test_runtime_dir=tmp_path)


def test_unsafe_zip_rejected_before_extraction(tmp_path):
    zip_path = tmp_path / "bad.zip"
    with ZipFile(zip_path, "w") as bundle:
        bundle.writestr("SimulTransOverlay/_internal/vcomp140.dll", b"unexpected")
    with pytest.raises(ValueError, match="runtime audit"):
        verifier.verify(zip_path, tmp_path, False, False, test_runtime_dir=tmp_path)
    assert not (tmp_path / "解压测试").exists()


def test_mismatched_test_dll_rejected_without_modifying_bundle(tmp_path):
    target = tmp_path / "unpacked"
    target.mkdir()
    for name in verifier.TEST_RUNTIME:
        (tmp_path / name).write_bytes(b"untrusted")
    with pytest.raises(ValueError, match="SHA-256"):
        verifier._stage_runtime(tmp_path, target)
    assert not list(target.iterdir())


def test_runtime_probe_rejects_incorrect_success(tmp_path, monkeypatch):
    monkeypatch.setattr(verifier, "_system_runtime", lambda: (14, 30, 30708, 0))

    def fake(command, **kwargs):
        report = Path(command[command.index("--report") + 1])
        report.write_text(json.dumps(dict(ok=True, detected_runtime="14.30.30708.0",
                                          required_runtime="14.51.36231.0", error=None)))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(verifier.subprocess, "run", fake)
    with pytest.raises(RuntimeError, match="launcher"):
        verifier._check_runtime(tmp_path / "fixture.exe", tmp_path, {})
