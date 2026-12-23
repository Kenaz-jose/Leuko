from __future__ import annotations

import os
import re

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")  # must come before litellm

import litellm  # noqa: E402

from app.config import settings  # noqa: E402
from app.core.errors import LLMError  # noqa: E402
from app.core.user_settings import get_key, provider_of  # noqa: E402

litellm.drop_params = True   # skip options a provider rejects (some cloud models refuse temperature=0)

CLOUD_KEY_ENV = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "nvidia_nim": "NVIDIA_NIM_API_KEY",
    "groq": "GROQ_API_KEY",
}

def complete(messages: list[dict], model: str | None = None, timeout: int | None = None,
             max_tokens: int | None = None) -> str:
    model = model or settings.chat_model
    provider = provider_of(model)
    kwargs: dict = {}
    key: str | None = None
    if provider == "ollama":
        kwargs["api_base"] = settings.ollama_base_url
        kwargs["num_ctx"] = settings.ollama_num_ctx    # otherwise long prompts are silently cut
        if "qwen3" in model and settings.disable_thinking:
            last = messages[-1]
            messages = [*messages[:-1], {**last, "content": last["content"] + "\n\n/no_think"}]
    else:
        key = get_key(provider)
        if key:
            kwargs["api_key"] = key
        elif provider in CLOUD_KEY_ENV and not os.environ.get(CLOUD_KEY_ENV[provider]):
            raise LLMError(f"No API key saved for {provider}. Add one in Settings.")

    if max_tokens:
        # a rambling model cannot run for minutes; cloud models may spend tokens thinking first
        kwargs["max_tokens"] = max_tokens + (0 if provider == "ollama" else 1500)
    wait = timeout or settings.llm_timeout
    try:
        resp = litellm.completion(
            model=model, messages=messages, temperature=0, timeout=wait, **kwargs
        )
    except litellm.Timeout as e:
        raise LLMError(
            f"{model} did not answer within {wait}s. A local model on a slow machine may "
            "need a smaller model or a higher SA_LLM_TIMEOUT."
        ) from e
    except litellm.AuthenticationError as e:
        raise LLMError(f"Invalid or missing API key for {model}. Check it in Settings.") from e
    except litellm.RateLimitError as e:
        raise LLMError(f"Rate limit reached for {model}. Try again shortly.") from e
    except litellm.APIConnectionError as e:
        raise LLMError(f"Cannot reach the model server for {model}. Is it running?") from e
    except litellm.NotFoundError as e:
        raise LLMError(f"{model} was not found. Check the model name in Settings.") from e
    except Exception as e:
        text = str(e)
        if "missing credentials" in text.lower() or "api_key" in text.lower():
            raise LLMError(f"Invalid or missing API key for {model}. Check it in Settings.") from e
        message = f"Model call failed: {text}"
        raise LLMError(message.replace(key, "***") if key else message) from e
    text = resp.choices[0].message.content or ""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()