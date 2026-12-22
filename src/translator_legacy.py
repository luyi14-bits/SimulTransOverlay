"""Optional explicitly selected network backends. They are never offline fallbacks."""

import json
import os
from typing import Optional

import httpx

from .translator import TranslationContext


class _NetworkTranslator:
    endpoint: str
    model: str
    context: TranslationContext
    target_lang: str

    def translate(self, text: str, source_lang: Optional[str] = None,
                  target: Optional[str] = None) -> str:
        return "".join(self.translate_stream(text, target, source_lang=source_lang)).strip()

    def translate_stream(self, text: str, target: Optional[str] = None, *,
                         source_lang: Optional[str] = None):
        if not text.strip():
            return
        if os.environ.get("SIMULTRANS_OFFLINE") == "1":
            raise RuntimeError("离线模式已禁止使用网络翻译服务")
        destination = target or self.target_lang
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": f"Translate to {destination}. Return only the translation."},
                {"role": "user", "content": text},
            ],
            "stream": True,
        }
        chunks = []
        try:
            with httpx.Client(timeout=30) as client:
                with client.stream("POST", self.endpoint, json=body, headers=self._headers()) as response:
                    response.raise_for_status()
                    for line in response.iter_lines():
                        if not line or line.startswith(":"):
                            continue
                        if line.strip() == "data: [DONE]":
                            break
                        item = json.loads(line.removeprefix("data:").strip())
                        if "error" in item:
                            raise RuntimeError("翻译服务返回错误")
                        content = self._content(item)
                        if content:
                            chunks.append(content)
                            yield content
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise RuntimeError(f"翻译服务请求失败（{type(exc).__name__}）") from exc
        translation = "".join(chunks).strip()
        if not translation:
            raise RuntimeError("翻译服务未返回译文")
        self.context.add_turn(text, translation)


class OllamaClient(_NetworkTranslator):
    def __init__(self, base_url: str = "http://localhost:11434", model: str = "qwen2.5:3b",
                 context: Optional[TranslationContext] = None, target_lang: str = "zh"):
        self.base_url = base_url.rstrip("/")
        self.endpoint = f"{self.base_url}/api/chat"
        self.model = model
        self.context = context or TranslationContext()
        self.target_lang = target_lang

    def _headers(self):
        return {}

    def _content(self, item):
        return item.get("message", {}).get("content")


class DeepSeekClient(_NetworkTranslator):
    def __init__(self, api_base: str = "https://api.deepseek.com/v1", api_key: str = "",
                 model: str = "deepseek-chat", context: Optional[TranslationContext] = None,
                 target_lang: str = "zh"):
        self.api_base = api_base.rstrip("/")
        self.endpoint = f"{self.api_base}/chat/completions"
        self.api_key = api_key
        self.model = model
        self.context = context or TranslationContext()
        self.target_lang = target_lang

    def _headers(self):
        if not self.api_key:
            raise RuntimeError("DeepSeek 需要显式提供 API 密钥")
        return {"Authorization": f"Bearer {self.api_key}"}

    def _content(self, item):
        choices = item.get("choices")
        return choices[0].get("delta", {}).get("content") if choices else None
