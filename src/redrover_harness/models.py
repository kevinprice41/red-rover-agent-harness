"""Model calls leave through LiteLLM. The worker has no provider credentials."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import httpx

from redrover_harness.config import Settings

JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)
ThoughtFn = Callable[[str], None]


class ModelError(RuntimeError):
    pass


class Models:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def configured(self) -> bool:
        return bool(self.settings.litellm_url)

    def complete(
        self,
        *,
        alias: str,
        system: str,
        user: str,
        on_thought: ThoughtFn | None = None,
        reasoning: bool = False,
    ) -> str:
        if on_thought:
            try:
                return self._complete_stream(alias=alias, system=system, user=user, on_thought=on_thought, reasoning=reasoning)
            except ModelError:
                pass
        return self._complete_once(alias=alias, system=system, user=user, reasoning=reasoning, on_thought=on_thought)

    def complete_json(
        self,
        *,
        alias: str,
        system: str,
        user: str,
        on_thought: ThoughtFn | None = None,
        reasoning: bool = False,
    ) -> dict[str, Any]:
        text = self.complete(alias=alias, system=system, user=user, on_thought=on_thought, reasoning=reasoning)
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
        match = JSON_BLOCK.search(text)
        if not match:
            raise ModelError("model response was not JSON")
        parsed = json.loads(match.group(0))
        if not isinstance(parsed, dict):
            raise ModelError("model response was not a JSON object")
        return parsed

    def _headers(self) -> dict[str, str]:
        headers = {"content-type": "application/json"}
        if self.settings.litellm_api_key:
            headers["authorization"] = f"Bearer {self.settings.litellm_api_key}"
        return headers

    def _payload(self, *, alias: str, system: str, user: str, reasoning: bool, stream: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": alias or self.settings.litellm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
        }
        if reasoning:
            body["reasoning_effort"] = "medium"
        if stream:
            body["stream"] = True
        return body

    def _complete_once(
        self,
        *,
        alias: str,
        system: str,
        user: str,
        reasoning: bool,
        on_thought: ThoughtFn | None,
    ) -> str:
        if not self.settings.litellm_url:
            raise ModelError("LITELLM_URL is required for model steps")
        response = httpx.post(
            f"{self.settings.litellm_url.rstrip('/')}/v1/chat/completions",
            headers=self._headers(),
            json=self._payload(alias=alias, system=system, user=user, reasoning=reasoning, stream=False),
            timeout=60.0,
        )
        if response.status_code >= 400:
            raise ModelError(f"LiteLLM returned {response.status_code}: {response.text[:400]}")
        body = response.json()
        try:
            message = body["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelError("LiteLLM response did not contain a message") from exc
        thought = str(message.get("reasoning_content") or "")
        if thought and on_thought:
            on_thought(thought)
        return str(message.get("content") or "")

    def _complete_stream(
        self,
        *,
        alias: str,
        system: str,
        user: str,
        on_thought: ThoughtFn,
        reasoning: bool,
    ) -> str:
        if not self.settings.litellm_url:
            raise ModelError("LITELLM_URL is required for model steps")
        content: list[str] = []
        with httpx.stream(
            "POST",
            f"{self.settings.litellm_url.rstrip('/')}/v1/chat/completions",
            headers=self._headers(),
            json=self._payload(alias=alias, system=system, user=user, reasoning=reasoning, stream=True),
            timeout=60.0,
        ) as response:
            if response.status_code >= 400:
                raise ModelError(f"LiteLLM returned {response.status_code}: {response.read()[:400]!r}")
            for line in response.iter_lines():
                if not line:
                    continue
                payload = line[5:].strip() if line.startswith("data:") else line.strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                delta = ((chunk.get("choices") or [{}])[0] or {}).get("delta") or {}
                thought = str(delta.get("reasoning_content") or "")
                if thought:
                    on_thought(thought)
                piece = delta.get("content")
                if piece:
                    content.append(str(piece))
        text = "".join(content)
        if not text:
            raise ModelError("LiteLLM stream did not contain a message")
        return text
