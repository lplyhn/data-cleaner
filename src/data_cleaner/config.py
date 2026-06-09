from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .ai import DEFAULT_API_MODE, DEFAULT_BASE_URL, DEFAULT_MODEL, normalize_api_mode, normalize_base_url


@dataclass(frozen=True)
class AISettings:
    model: str
    base_url: str
    api_mode: str
    api_key: str | None
    api_key_source: str


def get_config_path() -> Path:
    configured_path = os.environ.get("DATA_CLEANER_CONFIG_PATH")
    if configured_path:
        return Path(configured_path)
    return Path.home() / ".data-cleaner" / "config.json"


def load_config() -> dict[str, Any]:
    path = get_config_path()
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def save_ai_settings(
    model: str | None,
    api_key: str | None,
    base_url: str | None = None,
    api_mode: str | None = None,
    clear_api_key: bool = False,
) -> AISettings:
    config = load_config()
    ai_config = config.get("ai")
    if not isinstance(ai_config, dict):
        ai_config = {}

    if model is not None and model.strip():
        ai_config["model"] = model.strip()
    if base_url is not None and base_url.strip():
        ai_config["base_url"] = normalize_base_url(base_url)
    if api_mode is not None and api_mode.strip():
        ai_config["api_mode"] = normalize_api_mode(api_mode)
    if clear_api_key:
        ai_config.pop("api_key", None)
    elif api_key is not None and api_key.strip():
        ai_config["api_key"] = api_key.strip()

    config["ai"] = ai_config
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    return get_ai_settings()


def get_ai_settings(
    model_override: str | None = None,
    base_url_override: str | None = None,
    api_mode_override: str | None = None,
) -> AISettings:
    config = load_config()
    ai_config = config.get("ai")
    if not isinstance(ai_config, dict):
        ai_config = {}

    api_key = ai_config.get("api_key")
    api_key_source = "config" if api_key else "missing"
    if not api_key:
        api_key = os.environ.get("OPENAI_API_KEY")
        api_key_source = "env" if api_key else "missing"

    model = (
        model_override
        or ai_config.get("model")
        or os.environ.get("DATA_CLEANER_MODEL")
        or DEFAULT_MODEL
    )
    base_url = base_url_override or ai_config.get("base_url") or os.environ.get("OPENAI_BASE_URL") or DEFAULT_BASE_URL
    api_mode = api_mode_override or ai_config.get("api_mode") or os.environ.get("OPENAI_API_MODE") or DEFAULT_API_MODE
    return AISettings(
        model=str(model),
        base_url=normalize_base_url(str(base_url)),
        api_mode=normalize_api_mode(str(api_mode)),
        api_key=api_key,
        api_key_source=api_key_source,
    )


def mask_api_key(api_key: str | None) -> str:
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "*" * len(api_key)
    return f"{api_key[:4]}...{api_key[-4:]}"
