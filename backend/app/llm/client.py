from __future__ import annotations

import litellm
import re

import os
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

from app.config import settings
from app.core.errors import LLMError


def complete(messages: list[dict], model: str | None = None) -> str:
    model = model or settings.chat_model
    kwargs = {"api_base": settings.ollama_base_url} if model.startswith("ollama/") else {}
    try:
        resp = litellm.completion(model=model, messages=messages,temperature=0, timeout=180, **kwargs)
    except litellm.AuthenticationError as e:
        raise LLMError(f"Invalid or missing API key for {model}.") from e
    except litellm.RateLimitError as e:
        raise LLMError(f"Rate limit reached for {model}. Try again shortly.") from e
    except litellm.APIConnectionError as e:
        raise LLMError(f"Cannot reach the model server for {model}. Is it running?") from e
    except Exception as e:
        raise LLMError(f"Model call failed: {e}") from e
    text = resp.choices[0].message.content or ""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()