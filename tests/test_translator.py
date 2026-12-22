"""Test translation routing, cache safety, and real inference when models exist."""
import hashlib
import zipfile

import pytest

from src import translation_models as models
from src.translator import (
    BuiltinTranslator, TranslationContext, TranslationModelError,
    _get_ct2_model_name, _resolve_lang, create_translator,
)


def test_live_context_and_factory():
    context = TranslationContext(max_turns=2)
    client = create_translator(source_lang="auto", target_lang="zh", context=context)
    assert isinstance(client, BuiltinTranslator)
    assert not client.is_ready()
    assert client.translate("   ") == ""
    assert list(client.translate_stream("")) == []
    for word in ("一", "二", "三"):
        assert client.translate(word, source_lang="zh-CN") == word
    assert context.history == [
        {"source": "二", "translation": "二"}, {"source": "三", "translation": "三"}
    ]
    context.clear()
    assert not context.history


def test_route_and_language_resolution():
    assert _resolve_lang("Japanese") == "ja"
    assert _resolve_lang("zh_TW") == "zh"
    assert _resolve_lang("en-US") == "en"
    assert _get_ct2_model_name("ja", "zh") == "translate-ja_en-1_1+translate-en_zh-1_9"
    assert _get_ct2_model_name("fr", "de") is None
    with pytest.raises(ValueError, match="auto"):
        BuiltinTranslator("auto", "zh").translate("text")
    with pytest.raises(ValueError, match="fr"):
        BuiltinTranslator("fr", "zh").prepare()
    with pytest.raises(ValueError, match="Unknown"):
        create_translator("not-an-engine")


def test_missing_offline_model_never_downloads(monkeypatch, tmp_path):
    monkeypatch.setenv("SIMULTRANS_MODEL_DIR", str(tmp_path))
    monkeypatch.setenv("SIMULTRANS_OFFLINE", "1")
    monkeypatch.setattr(models.requests, "get", lambda *_a, **_k: pytest.fail("network call"))
    translator = BuiltinTranslator("en", "zh")
    assert not translator.is_ready()
    with pytest.raises(TranslationModelError, match="translate-en_zh"):
        translator.translate("a test")
    assert not translator.context.history
    assert not list(tmp_path.iterdir())


def test_invalid_archive_and_cache_never_loaded(tmp_path, monkeypatch):
    package = models.PACKAGES["en", "zh"]
    monkeypatch.setenv("SIMULTRANS_MODEL_DIR", str(tmp_path))
    monkeypatch.delenv("SIMULTRANS_OFFLINE", raising=False)
    path = models.model_dir() / package.name
    path.mkdir(parents=True)
    (path / "keep").write_text("existing")

    class Corrupt:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def iter_content(self, chunk_size):
            yield b"truncated"

    monkeypatch.setattr(models.requests, "get", lambda *_a, **_k: Corrupt())
    progress = []
    with pytest.raises(TranslationModelError, match="校验失败"):
        models.prepare_model(package, progress.append)
    assert progress and package.name in progress[0]
    assert (path / "keep").read_text() == "existing"
    assert list(path.parent.iterdir()) == [path]


def test_extraction_ignores_unlisted_members_and_verifies_content(tmp_path):
    archive = tmp_path / "tiny.zip"
    filename = "model/model.bin"
    digest = hashlib.sha256(filename.encode() + b"\x003\x00abc").hexdigest()
    package = models.Package("test", "test", 0, "", digest, {filename: 3})
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr("test/model/model.bin", b"abc")
        output.writestr("test/stanza/data.pt", b"unused")
        output.writestr("test/../../unsafe", b"unused")
    cache = tmp_path / "cache"
    models._extract(archive, cache, package)
    assert (cache / filename).read_bytes() == b"abc"
    assert not (cache / "stanza").exists()
    assert not (tmp_path / "unsafe").exists()
    (cache / filename).write_bytes(b"xyz")
    assert not models._verified(cache, package)


@pytest.mark.parametrize("source,target,text,expected", [
    ("en", "zh", "This is a translation test.", "翻译"),
    ("zh", "en", "这是一个翻译测试。", "translation"),
    ("ja", "en", "今日はいい天気です。", "weather"),
    ("ja", "zh", "今日はいい天気です。", "天气"),
])
def test_installed_translation_models(source, target, text, expected, monkeypatch):
    monkeypatch.setenv("SIMULTRANS_OFFLINE", "1")
    translator = create_translator(source_lang="auto", target_lang=target)
    if not translator.is_ready(source_lang=source):
        pytest.skip("Install the matching Argos model(s) to run offline inference")
    translator.prepare(source_lang=source)
    result = "".join(translator.translate_stream(text, source_lang=source))
    assert expected in result.lower()
    assert translator.context.history == [{"source": text, "translation": result}]
    translator.unload()


@pytest.mark.parametrize("engine", ["ollama", "deepseek"])
def test_explicit_network_client_contract(monkeypatch, engine):
    import httpx
    import json

    def endpoint(request):
        body = json.loads(request.content)
        assert body["messages"][1]["content"] == "Hello"
        assert "zh" in body["messages"][0]["content"]
        if engine == "ollama":
            assert request.url.path == "/api/chat"
            data = '{"message":{"content":"你"}}\n{"message":{"content":"好"}}\n'
        else:
            assert request.url.path == "/v1/chat/completions"
            assert request.headers["Authorization"] == "Bearer test"
            data = 'data: {"choices":[{"delta":{"content":"你好"}}]}\n\ndata: [DONE]\n'
        return httpx.Response(200, content=data.encode())

    client_type = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: client_type(transport=httpx.MockTransport(endpoint), **kw))
    options = {"api_key": "test"} if engine == "deepseek" else {}
    client = create_translator(engine=engine, target_lang="zh", **options)
    monkeypatch.setenv("SIMULTRANS_OFFLINE", "1")
    with pytest.raises(RuntimeError, match="离线"):
        client.translate("Hello")
    monkeypatch.delenv("SIMULTRANS_OFFLINE")
    assert client.translate("Hello", source_lang="en") == "你好"
    assert client.context.history == [{"source": "Hello", "translation": "你好"}]


def test_frozen_unicode_cache_without_network(tmp_path, monkeypatch):
    """Native model readers must also work for Windows users with non-ASCII paths."""
    import shutil
    import sys

    package = models.PACKAGES["en", "zh"]
    installed = models.model_dir() / package.name
    if not models._verified(installed, package):
        pytest.skip("Install the en→zh model to test paths with non-ASCII characters")
    portable = tmp_path / "安装目录"
    shutil.copytree(installed, portable / "models" / "translation" / package.name)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(portable / "overlay.exe"))
    monkeypatch.setenv("SIMULTRANS_OFFLINE", "1")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "用户目录"))
    monkeypatch.delenv("SIMULTRANS_MODEL_DIR", raising=False)
    client = BuiltinTranslator("en", "zh")
    assert client.is_ready()
    assert "翻译" in client.translate("This is a translation test.")
    client.unload()


def test_short_dialogue_translation(monkeypatch):
    monkeypatch.setenv("SIMULTRANS_OFFLINE", "1")
    client = BuiltinTranslator("en", "zh")
    if not client.is_ready():
        pytest.skip("Install the en→zh model for dialogue regression tests")
    for spoken, expected in [
        ("Good morning.", "早"), ("Good evening.", "晚"), ("Good night.", "晚安"),
        ("I don't know.", "不知道"), ("I can't believe it.", "不敢相信"),
    ]:
        subtitle = client.translate(spoken)
        assert expected in subtitle and "曰" not in subtitle, (spoken, subtitle)
        assert all(not ("\ue000" <= char <= "\uf8ff") for char in subtitle)
    client.unload()
