from __future__ import annotations

import json
import os
from pathlib import Path

import keyring
from platformdirs import user_config_dir

from app.config import settings

CONFIG_DIR = Path(user_config_dir("study-assistant"))   # outside the vault
SETTINGS_FILE = CONFIG_DIR / "settings.json"
SECRETS_FILE = CONFIG_DIR / "secrets.json"
KEYRING_SERVICE = "study-assistant"
PROVIDERS = ("ollama", "openai", "anthropic", "gemini", "nvidia_nim", "groq")


def provider_of(model: str) -> str:
    return model.split("/", 1)[0]


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_private(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)             # atomic: a crash never leaves half a file


def apply_saved_settings() -> None:
    saved = _read(SETTINGS_FILE)
    if saved.get("chat_model"):
        settings.chat_model = saved["chat_model"]
    if saved.get("ollama_base_url"):
        settings.ollama_base_url = saved["ollama_base_url"]


def save_settings(chat_model: str, ollama_base_url: str) -> None:
    settings.chat_model = chat_model
    settings.ollama_base_url = ollama_base_url
    _write_private(
        SETTINGS_FILE, {"chat_model": chat_model, "ollama_base_url": ollama_base_url}
    )


def get_key(provider: str) -> str | None:
    try:
        key = keyring.get_password(KEYRING_SERVICE, provider)
        if key:
            return key
    except Exception:                 # no keychain service on this machine
        pass
    return _read(SECRETS_FILE).get(provider) or None


def key_location(provider: str) -> str | None:
    try:
        if keyring.get_password(KEYRING_SERVICE, provider):
            return "keychain"
    except Exception:
        pass
    return "file" if _read(SECRETS_FILE).get(provider) else None


def _drop_file_key(provider: str) -> None:
    secrets = _read(SECRETS_FILE)
    if secrets.pop(provider, None) is not None:
        _write_private(SECRETS_FILE, secrets)


def set_key(provider: str, key: str) -> None:
    try:
        keyring.set_password(KEYRING_SERVICE, provider, key)
        _drop_file_key(provider)
    except Exception:                 # fall back to an owner-only file
        secrets = _read(SECRETS_FILE)
        secrets[provider] = key
        _write_private(SECRETS_FILE, secrets)


def delete_key(provider: str) -> None:
    try:
        keyring.delete_password(KEYRING_SERVICE, provider)
    except Exception:
        pass
    _drop_file_key(provider)