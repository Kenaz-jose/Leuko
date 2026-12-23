from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.core.user_settings import (
    PROVIDERS, delete_key, key_location, provider_of, save_settings, set_key,
)
from app.llm.client import complete

router = APIRouter(tags=["settings"])


class SettingsBody(BaseModel):
    provider: Literal["ollama", "openai", "anthropic", "gemini", "nvidia_nim", "groq"]
    model: str = Field(min_length=1, max_length=100, pattern=r"^\S+$")
    ollama_base_url: str = Field(default="http://localhost:11434", max_length=200)


class KeyBody(BaseModel):
    api_key: str = Field(min_length=8, max_length=500)


def _view() -> dict:
    provider = provider_of(settings.chat_model)
    providers = list(PROVIDERS) + ([provider] if provider not in PROVIDERS else [])
    return {
        "provider": provider,
        "model": settings.chat_model.split("/", 1)[1] if "/" in settings.chat_model else "",
        "ollama_base_url": settings.ollama_base_url,
        "providers": providers,
        "keys": {p: key_location(p) for p in providers if p != "ollama"},   # where it is stored, never the key
    }


def _check_provider(provider: str) -> None:
    if provider not in PROVIDERS or provider == "ollama":
        raise HTTPException(400, "Unknown provider.")


@router.get("/settings")
def get_settings():
    return _view()


@router.put("/settings")
def put_settings(body: SettingsBody):
    url = body.ollama_base_url.strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        raise HTTPException(400, "The Ollama address must start with http:// or https://")
    save_settings(f"{body.provider}/{body.model}", url)
    return _view()


@router.put("/settings/keys/{provider}")
def put_key(provider: str, body: KeyBody):
    _check_provider(provider)
    set_key(provider, body.api_key.strip())
    return _view()


@router.delete("/settings/keys/{provider}")
def remove_key(provider: str):
    _check_provider(provider)
    delete_key(provider)
    return _view()


@router.post("/settings/test")
def test_model():
    start = time.time()
    reply = complete([{"role": "user", "content": "Reply with the single word: ok"}], timeout=120)
    return {
        "ok": True,
        "model": settings.chat_model,
        "seconds": round(time.time() - start, 1),
        "reply": reply[:80],
    }