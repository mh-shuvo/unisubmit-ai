"""The local LLM, served by Ollama."""

import os
from typing import Any

import httpx

from .. import config
from ..logs import logger


class IncompleteOllamaResponse(ValueError):
    pass


async def check_ollama() -> tuple[bool, str]:
    """Verify Ollama server is reachable and the configured model is available."""
    model = config.DEFAULT_LLM_MODEL
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(f"{config.OLLAMA_URL}/api/tags")
            r.raise_for_status()
            data = r.json()

        installed = [m["name"] for m in data.get("models", [])]
        # Match by exact name or by base name (without tag)
        model_ready = any(m == model or m.split(":")[0] == model.split(":")[0] for m in installed)
        if not model_ready:
            return False, f"Model '{model}' not found. Installed: {installed or ['(none)']}"
        return True, f"model='{model}'  url={config.OLLAMA_URL}"
    except httpx.ConnectError:
        return False, f"Cannot reach Ollama at {config.OLLAMA_URL} (connection refused)"
    except Exception as exc:  # noqa: BLE001 - reported by the pre-flight banner
        return False, str(exc)


async def installed_models() -> list[str]:
    """Names of the models Ollama has pulled; raises when it is unreachable."""
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.get(config.OLLAMA_URL.rstrip("/") + "/api/tags")
        response.raise_for_status()
        return [model.get("name", "") for model in response.json().get("models", [])]


async def call_ollama(model: str, prompt: str, json_mode: bool = False) -> str:
    num_ctx = int(os.getenv("OLLAMA_NUM_CTX", "16384"))
    num_predict = int(os.getenv("OLLAMA_NUM_PREDICT", "4096"))
    # Ollama truncates an oversized prompt from the front without reporting it,
    # which silently drops the instructions and schema and makes every rule come
    # back NOT VERIFIED. Log it instead of failing a submission mysteriously.
    budget = num_ctx - num_predict
    estimated_tokens = int(len(prompt) / config.CHARS_PER_TOKEN)
    if estimated_tokens > budget:
        logger.warning(
            "Prompt likely exceeds context budget model=%s prompt_chars=%s "
            "estimated_tokens=%s num_ctx=%s usable_budget=%s; Ollama will truncate",
            model,
            len(prompt),
            estimated_tokens,
            num_ctx,
            budget,
        )
    payload: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0,
            "num_ctx": num_ctx,
            "num_predict": num_predict,
        },
    }
    if json_mode:
        # Ollama JSON mode substantially reduces malformed Qwen output.
        payload["format"] = "json"
        # Avoid spending the structured-output budget on Qwen reasoning.
        payload["think"] = os.getenv("OLLAMA_JSON_THINK", "false").lower() == "true"
    async with httpx.AsyncClient(timeout=config.OLLAMA_TIMEOUT) as client:
        response = await client.post(
            config.OLLAMA_URL.rstrip("/") + "/api/generate",
            json=payload,
        )
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict) or not isinstance(body.get("response"), str):
            raise ValueError("Ollama returned no textual response")
        if body.get("done") is False or body.get("done_reason") == "length":
            logger.warning(
                "Ollama output truncated model=%s reason=%s eval_count=%s prompt_eval_count=%s",
                model,
                body.get("done_reason"),
                body.get("eval_count"),
                body.get("prompt_eval_count"),
            )
            raise IncompleteOllamaResponse(
                "Ollama response was incomplete; increase the model context/output budget"
            )
        answer: str = body["response"]
        return answer.strip()
