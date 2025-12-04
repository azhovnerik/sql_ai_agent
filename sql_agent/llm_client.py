# sql_agent/llm_client.py
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import os
from typing import Any

import httpx


@dataclass
class LLMResponse:
    """Response from LLM with token usage information."""
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class LLMClient(ABC):
    @abstractmethod
    async def chat(self, system: str, user: str) -> LLMResponse:
        """
        Return LLM response with token usage information.
        """
        raise NotImplementedError


class OpenRouterLLMClient(LLMClient):
    """
    LLM client implementation via OpenRouter (https://openrouter.ai/).

    Requires:
    - environment variable OPENROUTER_API_KEY
    - optionally OPENROUTER_MODEL (default: openai/gpt-4.1-mini)
    - optionally OPENROUTER_SITE_URL, OPENROUTER_APP_NAME (for correct headers)
    """

    def __init__(
            self,
            model: str | None = None,
            api_key: str | None = None,
            timeout: float = 60.0,
    ) -> None:
        self.model = model or os.getenv("OPENROUTER_MODEL", "openai/gpt-4.1-mini")
        self.api_key = api_key or os.getenv("OPENROUTER_API_KEY")
        if not self.api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not set")
        self.timeout = timeout
        self.base_url = "https://openrouter.ai/api/v1/chat/completions"

    async def chat(self, system: str, user: str) -> LLMResponse:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            # OpenRouter recommends these headers (can be set via env)
            "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "https://localhost"),
            "X-Title": os.getenv("OPENROUTER_APP_NAME", "SQL Agent"),
        }

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(self.base_url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

        try:
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            return LLMResponse(
                content=content,
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
                total_tokens=usage.get("total_tokens", 0),
            )
        except (KeyError, IndexError) as exc:
            raise RuntimeError(f"Unexpected OpenRouter response: {data}") from exc


# Keep a stub just in case you want to run without network
class DummyLLMClient(LLMClient):
    async def chat(self, system: str, user: str) -> LLMResponse:  # noqa: D401
        """
        Stub for tests without real LLM.
        """
        return LLMResponse(
            content="This is a dummy LLM response. "
                    "Implement a real LLM call in LLMClient or use OpenRouterLLMClient.",
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
        )
