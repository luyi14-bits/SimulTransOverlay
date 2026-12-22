"""Windows subtitle overlay and non-interactive diagnostics."""
import argparse
from dataclasses import asdict
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import time


def _arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="override the per-user YAML settings")
    parser.add_argument("--offline", action="store_true", help="use only verified local models")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--input", type=Path, help="transcribe and translate a local media file")
    actions.add_argument("--check-audio", action="store_true", help="count playback frames only")
    actions.add_argument("--list-devices", action="store_true", help="list playback loopbacks")
    actions.add_argument("--prepare", choices=["en", "ja", "zh"], help="prepare models for a source language")
    parser.add_argument("--verify-overlay", action="store_true", help="check Qt rendering offscreen with --input")
    parser.add_argument("--report", type=Path, help="save diagnostic results as UTF-8 JSON")
    args = parser.parse_args(argv)
    if args.verify_overlay and not args.input:
        parser.error("--verify-overlay requires --input")
    return args


def _check_audio(config):
    from src.audio_capture import AudioCapture
    errors = []
    capture = AudioCapture(device_name=config["audio"]["device_name"])
    capture.set_error_callback(errors.append)
    try:
        capture.start()
        time.sleep(0.8)
    finally:
        capture.stop()
    if errors:
        raise RuntimeError(errors[0])
    if not capture.captured_frames:
        raise RuntimeError("未收到回环音频帧。请确认所选输出设备正在播放声音。")
    return dict(sample_rate=capture.sample_rate, channels=capture.channels,
                frames=capture.captured_frames)


def _prepare(config, language):
    from src.model_manager import ModelManager
    from src.translator import create_translator
    model = config["asr"]["model"]
    ModelManager().download(model)
    target = config["translation"]["target_language"]
    translator = create_translator(source_lang=language, target_lang=target)
    try:
        translator.prepare()
    finally:
        translator.unload()
    return dict(model=model, source=language, target=target)


def _replay(args, config):
    if not args.input.is_file():
        raise FileNotFoundError(args.input)
    ui = None
    if args.verify_overlay:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from src.subtitle_overlay import OverlayApp
        ui = OverlayApp(config)
        ui.overlay.show()
    from src.session import replay
    captions = []

    def receive(item):
        captions.append(asdict(item))
        if ui:
            ui.overlay.show_text(item.text)

    try:
        metrics = replay(args.input.resolve(), config, receive, lambda message: None)
        result = dict(captions=captions, metrics=asdict(metrics))
        if ui:
            ui.app.processEvents()
            label = ui.overlay.current_label
            if not captions or label.text() != captions[-1]["text"] or not label.isVisible():
                raise RuntimeError("No matching subtitle in the Qt overlay")
            if ui.overlay.grab().isNull():
                raise RuntimeError("Qt overlay could not be rendered")
            result["overlay_text"] = label.text()
        return result
    finally:
        if ui:
            ui.close()


def run_live(config, config_path=None):
    from src.subtitle_overlay import OverlayApp
    from PySide6.QtCore import QTimer
    ui = OverlayApp(config, config_path)
    ui.show_status("正在启动系统声音捕获…")
    pipeline = None

    def start():
        nonlocal pipeline
        try:
            from src.session import SimulTransPipeline
            pipeline = SimulTransPipeline(
                config, lambda item: ui.overlay.show_text(item.text), ui.show_status,
            )
            pipeline.start()
        except Exception as exc:
            logging.error("Startup failed (%s)", type(exc).__name__)
            if pipeline:
                pipeline.stop()
            ui.show_status(f"启动失败 · {str(exc)[:180]}。请检查设置后重启。")

    QTimer.singleShot(0, start)
    try:
        return ui.show()
    finally:
        if pipeline:
            pipeline.stop()


def _report(data, path):
    message = json.dumps(data, ensure_ascii=False, indent=2)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(message + "\n", encoding="utf-8")
    if sys.stdout:
        print(message)


def main(argv=None):
    args = _arguments(argv)
    if args.offline:
        os.environ["SIMULTRANS_OFFLINE"] = "1"
    live = not (args.list_devices or args.check_audio or args.prepare or args.input)
    try:
        from src.config_loader import load_config
        from src.model_manager import data_dir
        if live:
            directory = data_dir() / "logs"
            directory.mkdir(parents=True, exist_ok=True)
            logging.basicConfig(
                level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                handlers=[RotatingFileHandler(directory / "overlay.log", maxBytes=512 * 1024,
                                              backupCount=2, encoding="utf8")],
            )
        config = load_config(args.config)
        if live:
            return run_live(config, args.config)
        if args.list_devices:
            from src.audio_capture import list_loopback_devices
            result = dict(devices=list_loopback_devices())
        elif args.check_audio:
            result = _check_audio(config)
        elif args.prepare:
            result = _prepare(config, args.prepare)
        else:
            result = _replay(args, config)
        _report({"ok": True, **result}, args.report)
        return 0
    except Exception as exc:
        error = f"{type(exc).__name__} · {exc}"
        try:
            _report(dict(ok=False, error=error), args.report)
        except OSError as save_error:
            if sys.stderr:
                print(save_error, file=sys.stderr)
        if live and sys.platform == "win32" and not sys.stdout:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, error, "SimulTransOverlay 启动失败", 0x10)
        return 1


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
