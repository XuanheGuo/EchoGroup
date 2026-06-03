from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import httpx


class LLMError(RuntimeError):
    pass


@dataclass(slots=True)
class LLMClient:
    base_url: str
    api_key: str
    model: str
    timeout_seconds: float = 60.0

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.model and self.base_url)

    async def chat(self, messages: list[dict[str, str]], temperature: float = 0.7) -> str:
        if not self.configured:
            raise LLMError("LLM is not configured. Set OPENAI_BASE_URL, OPENAI_API_KEY, and OPENAI_MODEL.")

        url = self.base_url.rstrip("/") + "/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.post(url, headers=headers, json=payload)
        if response.status_code >= 400:
            raise LLMError(f"LLM request failed: {response.status_code} {response.text[:500]}")
        data = response.json()
        try:
            return str(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected LLM response: {json.dumps(data, ensure_ascii=False)[:500]}") from exc
