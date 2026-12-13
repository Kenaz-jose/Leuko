from __future__ import annotations

import os
import re

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")  # must come before litellm

import litellm  # noqa: E402

from app.config import settings  # noqa: E402
from app.core.errors import LLMError  # noqa: E402


def complete(messages: list[dict], model: str | None = None) -> str:
    model = model or settings.chat_model
    kwargs: dict = {}
    if model.startswith("ollama/"):
        kwargs["api_base"] = settings.ollama_base_url
        if "qwen3" in model and settings.disable_thinking:
            last = messages[-1]
            messages = [*messages[:-1], {**last, "content": last["content"] + "\n\n/no_think"}]
    try:
        resp = litellm.completion(
            model=model,
            messages=messages,
            temperature=0,
            timeout=settings.llm_timeout,
            **kwargs,
        )
    except litellm.Timeout as e:
        raise LLMError(
            f"{model} did not answer within {settings.llm_timeout}s. A local model on a slow "
            "machine may need a smaller model or a higher SA_LLM_TIMEOUT."
        ) from e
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