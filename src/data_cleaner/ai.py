from __future__ import annotations

import json
import os
import gzip
import base64
import urllib.error
import urllib.request
from dataclasses import dataclass


DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_API_MODE = "auto"
API_MODES = {"auto", "responses", "chat_completions"}


@dataclass(frozen=True)
class ProofreadResult:
    corrected_text: str
    changes: list[str]


class AIProofreader:
    def proofread(self, text: str) -> ProofreadResult:
        raise NotImplementedError


class ImageTextExtractor:
    def extract_text(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        raise NotImplementedError


class NoopProofreader(AIProofreader):
    def proofread(self, text: str) -> ProofreadResult:
        return ProofreadResult(corrected_text=text, changes=[])


class NoopImageTextExtractor(ImageTextExtractor):
    def extract_text(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        return ""


class OpenAIProofreader(AIProofreader):
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        api_mode: str | None = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.model = model or os.environ.get("DATA_CLEANER_MODEL", DEFAULT_MODEL)
        self.base_url = normalize_base_url(base_url or os.environ.get("OPENAI_BASE_URL") or DEFAULT_BASE_URL)
        self.api_mode = normalize_api_mode(api_mode or os.environ.get("OPENAI_API_MODE") or DEFAULT_API_MODE)
        if not self.api_key:
            raise RuntimeError("缺少 OPENAI_API_KEY，无法启用 AI 校对")

    def proofread(self, text: str) -> ProofreadResult:
        if not text.strip():
            return ProofreadResult(corrected_text=text, changes=[])

        if self._effective_api_mode() == "chat_completions":
            return self._proofread_with_chat_completions(text)
        return self._proofread_with_responses(text)

    def _effective_api_mode(self) -> str:
        if self.api_mode != "auto":
            return self.api_mode
        return "responses" if self.base_url == DEFAULT_BASE_URL else "chat_completions"

    def _proofread_with_responses(self, text: str) -> ProofreadResult:
        payload = {
            "model": self.model,
            "input": [
                {
                    "role": "system",
                    "content": [
                        {
                            "type": "input_text",
                            "text": (
                                "你是中文文档校对助手。只修改错别字、明显病句、标点误用和用词不当。"
                                "不得总结、扩写、删减事实信息，不得改变段落原意。返回 JSON。"
                            ),
                        }
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": text,
                        }
                    ],
                },
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "proofread_result",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "corrected_text": {"type": "string"},
                            "changes": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                        "required": ["corrected_text", "changes"],
                    },
                }
            },
        }
        body = self._post_json("/responses", payload)
        parsed = json.loads(_extract_output_text(body))
        return _proofread_result_from_json(parsed, text)

    def _proofread_with_chat_completions(self, text: str) -> ProofreadResult:
        payload = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _proofread_prompt()},
                {"role": "user", "content": f"请校对以下文本，并只返回指定 JSON：\n{text}"},
            ],
        }
        body = self._post_json("/chat/completions", payload)
        content = _extract_chat_message_content(body)
        parsed = json.loads(_extract_json_text(content))
        return _proofread_result_from_json(parsed, text)

    def _post_json(self, path: str, payload: dict) -> object:
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
                headers = getattr(response, "headers", {})
                content_encoding = headers.get("Content-Encoding", "") if headers is not None else ""
                if content_encoding.lower() == "gzip" or data.startswith(b"\x1f\x8b"):
                    data = gzip.decompress(data)
                return json.loads(data.decode("utf-8"))
        except urllib.error.HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OpenAI API 请求失败（{path}）：{error.code} {details}") from error


class OpenAIImageTextExtractor(ImageTextExtractor):
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ) -> None:
        self.client = OpenAIProofreader(
            api_key=api_key,
            model=model,
            base_url=base_url,
            api_mode="chat_completions",
        )

    def extract_text(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        if not image_bytes:
            return ""
        data_url = f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
        payload = {
            "model": self.client.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是 OCR 助手。只识别图片中的可见文字，保持原始阅读顺序。"
                        "不要解释，不要补充不存在的内容。只返回 JSON："
                        '{"text":"识别出的文字"}'
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "请识别这张图片中的文字，只返回 JSON。"},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                },
            ],
        }
        body = self.client._post_json("/chat/completions", payload)
        content = _extract_chat_message_content(body)
        parsed = json.loads(_extract_json_text(content))
        text = parsed.get("text") if isinstance(parsed, dict) else ""
        return text.strip() if isinstance(text, str) else ""


def _extract_output_text(payload: object) -> str:
    if isinstance(payload, dict):
        if payload.get("type") == "output_text" and isinstance(payload.get("text"), str):
            return payload["text"]
        for value in payload.values():
            try:
                return _extract_output_text(value)
            except ValueError:
                continue
    if isinstance(payload, list):
        for value in payload:
            try:
                return _extract_output_text(value)
            except ValueError:
                continue
    raise ValueError("OpenAI API 响应中没有找到 output_text")


def _extract_chat_message_content(payload: object) -> str:
    if not isinstance(payload, dict):
        raise ValueError("Chat Completions 响应格式不正确")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("Chat Completions 响应中没有 choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise ValueError("Chat Completions 响应中没有 message")
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [part.get("text", "") for part in content if isinstance(part, dict)]
        return "\n".join(part for part in parts if part)
    raise ValueError("Chat Completions 响应中没有文本内容")


def _extract_json_text(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`").strip()
        if stripped.startswith("json"):
            stripped = stripped[4:].strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("AI 响应不是有效 JSON")
    return stripped[start : end + 1]


def _proofread_prompt() -> str:
    return (
        "你是中文文档校对助手。只修改错别字、明显病句、标点误用和用词不当。"
        "不得总结、扩写、删减事实信息，不得改变段落原意。"
        "只返回 JSON，不要返回 Markdown。JSON 格式："
        '{"corrected_text":"校对后的文本","changes":["修改说明"]}'
    )


def _proofread_result_from_json(payload: object, original_text: str) -> ProofreadResult:
    if not isinstance(payload, dict):
        return ProofreadResult(corrected_text=original_text, changes=[])
    corrected_text = payload.get("corrected_text")
    if not isinstance(corrected_text, str):
        return ProofreadResult(corrected_text=original_text, changes=[])
    changes = payload.get("changes")
    if not isinstance(changes, list):
        changes = []
    return ProofreadResult(
        corrected_text=corrected_text,
        changes=[str(change) for change in changes],
    )


def normalize_base_url(base_url: str) -> str:
    value = base_url.strip()
    if not value:
        return DEFAULT_BASE_URL
    return value.rstrip("/")


def normalize_api_mode(api_mode: str) -> str:
    value = api_mode.strip()
    if value not in API_MODES:
        return DEFAULT_API_MODE
    return value
