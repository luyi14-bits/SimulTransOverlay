"""Offline subtitle translation with pinned Argos CT2 and SentencePiece models."""

import re
import threading
from contextlib import ExitStack
from pathlib import Path
from typing import Optional

from .translation_models import (
    PACKAGES, Progress, TranslationModelError, is_installed, model_dir, notify, prepare_model,
)

LANG_ALIAS = {
    "ja": "ja", "japanese": "ja", "日语": "ja",
    "en": "en", "english": "en", "英语": "en",
    "zh": "zh", "chinese": "zh", "中文": "zh", "汉语": "zh",
}


def _get_model_dir() -> Path:
    return model_dir()


def _resolve_lang(lang: str) -> str:
    value = (lang or "auto").strip().lower().replace("_", "-")
    return LANG_ALIAS.get(value.split("-", 1)[0], value)


def _route(source: str, target: str) -> tuple[tuple[str, str], ...]:
    source, target = _resolve_lang(source), _resolve_lang(target)
    if "auto" in (source, target):
        raise ValueError("auto 模式需要语音识别提供实际的源语言并指定目标语言")
    if source == target:
        return ()
    if (source, target) in PACKAGES:
        return ((source, target),)
    if (source, "en") in PACKAGES and ("en", target) in PACKAGES:
        return ((source, "en"), ("en", target))
    raise ValueError(f"暂不支持离线翻译 {source} → {target}")


def _get_ct2_model_name(src: str, tgt: str) -> Optional[str]:
    try:
        return "+".join(PACKAGES[key].name for key in _route(src, tgt)) or None
    except ValueError:
        return None


_UNRENDERABLE = re.compile(r"[\ue000-\uf8ff\ufffd]")


def _decode(tokenizer, translator, pieces, beam_size: int) -> tuple[str, float]:
    if not pieces or len(pieces) > 512:
        raise TranslationModelError("翻译字幕段为空或过长，请缩短语音分段")
    batch = translator.translate_batch(
        [pieces], beam_size=beam_size, replace_unknowns=True, return_scores=True,
        max_input_length=512, max_decoding_length=min(512, max(48, len(pieces) * 4)),
        no_repeat_ngram_size=3,
    )
    if not batch or not batch[0].hypotheses:
        raise TranslationModelError("翻译模型未返回译文")
    text = tokenizer.decode_pieces(batch[0].hypotheses[0]).replace("▁", " ").strip()
    return text, batch[0].scores[0]


def _translate_segment(key, text, tokenizer, translator) -> str:
    pieces = tokenizer.encode(text, out_type=str)
    result, score = _decode(tokenizer, translator, pieces, beam_size=4)
    # Argos en→zh 1.9 can misread isolated speech as an archaic citation or
    # output private-use glyphs. Retry uncertain short lines in dialogue context.
    if (key == ("en", "zh") and len(pieces) <= 24 and not re.search(r'["“”]', text)
            and (score < -1.05 or result.endswith(".") or _UNRENDERABLE.search(result))):
        line = text.strip()
        if not line.endswith((".", "?", "!")):
            line += "."
        quoted = tokenizer.encode(f"“{line}”", out_type=str)
        candidate, _ = _decode(tokenizer, translator, quoted, beam_size=3)
        match = re.fullmatch(r'[“"]([^“”"]+)[”"]([。！？!?.,]?)', candidate)
        if match:
            candidate = match[1].strip()
            if not candidate.endswith(("。", "！", "？", "!", "?", ".")):
                candidate += match[2]
        if re.search(r"[\u4e00-\u9fff]", candidate) and not re.search(r'["“”]', candidate):
            if not _UNRENDERABLE.search(candidate):
                result = candidate
    if not result or _UNRENDERABLE.search(result):
        raise TranslationModelError("翻译模型返回空译文或无法显示的字符")
    return result


class TranslationContext:
    def __init__(self, max_turns: int = 5):
        if max_turns < 0:
            raise ValueError("max_turns must be nonnegative")
        self.max_turns = max_turns
        self.history: list[dict[str, str]] = []

    def add_turn(self, source: str, translation: str) -> None:
        self.history.append({"source": source, "translation": translation})
        if len(self.history) > self.max_turns:
            self.history.pop(0)

    def clear(self) -> None:
        self.history.clear()


class BuiltinTranslator:
    """Translate short subtitle segments. Only the first use of a missing model needs a network."""

    def __init__(
        self,
        source_lang: str = "ja",
        target_lang: str = "zh",
        model_name: Optional[str] = None,
        context: Optional[TranslationContext] = None,
        progress: Progress = None,
    ):
        self.source_lang = _resolve_lang(source_lang)
        self.target_lang = _resolve_lang(target_lang)
        self.context = context or TranslationContext()
        self.progress = progress
        self._lock = threading.RLock()
        self._loaded = {}
        self.model_name = _get_ct2_model_name(self.source_lang, self.target_lang)
        if model_name is not None and model_name != self.model_name:
            raise ValueError("Use the verified model package for this language pair")

    def _steps(self, source_lang, target):
        return _route(source_lang or self.source_lang, target or self.target_lang)

    def is_ready(self, source_lang: Optional[str] = None, target: Optional[str] = None) -> bool:
        """Fast local manifest check. prepare() performs full integrity validation."""
        try:
            steps = self._steps(source_lang, target)
        except ValueError:
            return False
        return all(key in self._loaded or is_installed(PACKAGES[key]) for key in steps)

    def prepare(self, source_lang: Optional[str] = None, target: Optional[str] = None,
                progress: Progress = None) -> None:
        """Download missing models and initialize inference on the caller's worker thread."""
        progress = progress or self.progress
        with self._lock:
            for key in self._steps(source_lang, target):
                if key in self._loaded:
                    continue
                package = PACKAGES[key]
                folder = prepare_model(package, progress)
                notify(progress, f"正在加载翻译模型 {package.name}")
                try:
                    import ctranslate2
                    import sentencepiece

                    # Native Windows file APIs in some wheels reject non-ASCII paths.
                    # Python opens the verified files without changing the user's locale.
                    tokenizer = sentencepiece.SentencePieceProcessor(
                        model_proto=(folder / "sentencepiece.model").read_bytes()
                    )
                    with ExitStack() as stack:
                        model = folder / "model"
                        files = None
                        if not str(model).isascii():
                            files = {
                                Path(name).name: stack.enter_context((folder / name).open("rb"))
                                for name in package.files if name.startswith("model/")
                            }
                        translator = ctranslate2.Translator(
                            str(model) if files is None else package.name, files=files,
                            device="cpu", compute_type="int8", intra_threads=3,
                        )
                except (ImportError, OSError, RuntimeError, ValueError) as exc:
                    raise TranslationModelError(
                        f"无法加载翻译模型 {package.name}，请检查 CTranslate2 和 SentencePiece"
                    ) from exc
                self._loaded[key] = (tokenizer, translator)
                notify(progress, f"翻译模型已就绪 {package.name}")

    def unload(self) -> None:
        with self._lock:
            self._loaded.clear()

    def translate(self, text: str, source_lang: Optional[str] = None,
                  target: Optional[str] = None) -> str:
        if not text.strip():
            return ""
        with self._lock:
            self.prepare(source_lang=source_lang, target=target)
            result = text
            for key in self._steps(source_lang, target):
                result = _translate_segment(key, result, *self._loaded[key])
            self.context.add_turn(text, result)
            return result

    def translate_stream(self, text: str, target: Optional[str] = None, *,
                         source_lang: Optional[str] = None):
        # CT2 resolves the best beam for a complete subtitle. Never display intermediate
        # English from a Japanese-to-Chinese translation or simulate token streaming.
        result = self.translate(text, source_lang=source_lang, target=target)
        if result:
            yield result


def create_translator(
    engine: str = "builtin",
    source_lang: str = "ja",
    target_lang: str = "zh",
    context: Optional[TranslationContext] = None,
    progress: Progress = None,
    **options,
):
    """Only select an external service when the caller explicitly requests it."""
    if engine == "builtin":
        return BuiltinTranslator(
            source_lang=source_lang, target_lang=target_lang, context=context,
            progress=progress, **options,
        )
    if engine == "ollama":
        from .translator_legacy import OllamaClient
        return OllamaClient(context=context, target_lang=target_lang, **options)
    if engine == "deepseek":
        from .translator_legacy import DeepSeekClient
        return DeepSeekClient(context=context, target_lang=target_lang, **options)
    raise ValueError(f"Unknown translation engine: {engine}")
