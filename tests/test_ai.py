import json
import gzip

from data_cleaner import ai
from data_cleaner.ai import DEFAULT_BASE_URL, OpenAIProofreader, normalize_api_mode, normalize_base_url


def test_normalize_base_url_strips_trailing_slash() -> None:
    assert normalize_base_url("https://example.test/v1/") == "https://example.test/v1"


def test_openai_proofreader_uses_custom_base_url() -> None:
    proofreader = OpenAIProofreader(
        api_key="sk-test",
        model="gpt-test",
        base_url="https://example.test/openai/v1/",
    )

    assert proofreader.base_url == "https://example.test/openai/v1"


def test_empty_base_url_uses_default() -> None:
    assert normalize_base_url("   ") == DEFAULT_BASE_URL


def test_unknown_api_mode_uses_auto() -> None:
    assert normalize_api_mode("unknown") == "auto"


def test_auto_mode_uses_chat_completions_for_custom_base_url(monkeypatch) -> None:
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return json.dumps(
                {
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {"corrected_text": "改好文本", "changes": ["测试修改"]},
                                    ensure_ascii=False,
                                )
                            }
                        }
                    ]
                },
                ensure_ascii=False,
            ).encode("utf-8")

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr(ai.urllib.request, "urlopen", fake_urlopen)
    proofreader = OpenAIProofreader(
        api_key="sk-test",
        model="ouyi-5-preview-thinking",
        base_url="https://api.rcouyi.com/v1",
        api_mode="auto",
    )

    result = proofreader.proofread("错字")

    assert captured["url"] == "https://api.rcouyi.com/v1/chat/completions"
    assert captured["body"]["model"] == "ouyi-5-preview-thinking"
    assert captured["body"]["response_format"] == {"type": "json_object"}
    assert result.corrected_text == "改好文本"


def test_chat_completions_accepts_gzip_response(monkeypatch) -> None:
    class FakeHeaders(dict):
        def get(self, key, default=None):
            return super().get(key, default)

    class FakeResponse:
        headers = FakeHeaders({"Content-Encoding": "gzip"})

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            payload = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"corrected_text": "压缩响应", "changes": []},
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }
            return gzip.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    monkeypatch.setattr(ai.urllib.request, "urlopen", lambda request, timeout: FakeResponse())
    proofreader = OpenAIProofreader(
        api_key="sk-test",
        model="gpt-test",
        base_url="https://example.test/v1",
        api_mode="chat_completions",
    )

    result = proofreader.proofread("测试")

    assert result.corrected_text == "压缩响应"


def test_chat_completions_preserves_original_when_json_schema_is_wrong(monkeypatch) -> None:
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            payload = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"assistant": "OuYi", "message": "您好"},
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }
            return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    monkeypatch.setattr(ai.urllib.request, "urlopen", lambda request, timeout: FakeResponse())
    proofreader = OpenAIProofreader(
        api_key="sk-test",
        model="ouyi-5-preview-thinking",
        base_url="https://api.rcouyi.com/v1",
        api_mode="chat_completions",
    )

    result = proofreader.proofread("原文")

    assert result.corrected_text == "原文"
    assert result.changes == []
