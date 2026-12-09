from typing import Any

import httpx

from relocation_intelligence.config.settings import Settings
from relocation_intelligence.infrastructure.llm.contracts import (
    LLMRequest,
    LLMResponse,
    ModelInfo,
    ProviderError,
)


class HTTPProvider:
    name: str
    timeout_seconds: float

    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self.client = client

    async def request_json(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            if self.client is not None:
                response = await self.client.request(
                    method,
                    url,
                    headers=headers,
                    json=body,
                )
            else:
                async with httpx.AsyncClient(
                    timeout=self.timeout_seconds,
                ) as client:
                    response = await client.request(
                        method,
                        url,
                        headers=headers,
                        json=body,
                    )

            response.raise_for_status()
            payload = response.json()

            if not isinstance(payload, dict):
                raise ProviderError(f"{self.name} returned an invalid response.")

            return payload
        except httpx.HTTPStatusError as exc:
            # Preserve a bounded response-body excerpt for diagnosing provider failures.
            detail = " ".join(exc.response.text.split())[:1200]
            message = f"{self.name} returned HTTP {exc.response.status_code}."
            if detail:
                message += f" Provider detail: {detail}"
            raise ProviderError(message) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name} request failed: {type(exc).__name__}.") from exc
        except ValueError as exc:
            raise ProviderError(f"{self.name} returned invalid JSON.") from exc


class OllamaProvider(HTTPProvider):
    name = "ollama"

    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(settings, client)
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.timeout_seconds = settings.ollama_timeout_seconds

    async def list_models(self) -> list[ModelInfo]:
        payload = await self.request_json("GET", f"{self.base_url}/api/tags")
        models = payload.get("models", [])

        if not isinstance(models, list):
            raise ProviderError("Ollama returned an invalid model list.")

        results = []
        for item in models:
            if not isinstance(item, dict) or not item.get("name"):
                continue

            results.append(
                ModelInfo(
                    provider=self.name,
                    id=item["name"],
                    name=item.get("model") or item["name"],
                    context_length=None,
                )
            )

        return results

    async def generate(self, request: LLMRequest) -> LLMResponse:
        messages = list(request.messages)
        model_id = request.model.strip().lower()
        is_qwen3 = model_id == "qwen3" or model_id.startswith("qwen3:")

        body: dict[str, Any] = {
            "model": request.model,
            "messages": [message.model_dump() for message in messages],
            "stream": False,
            "options": {
                "temperature": request.temperature,
                "num_predict": request.max_tokens,
                "num_ctx": 8192,
            },
        }

        if is_qwen3:
            # Disable Qwen3 thinking through Ollama's API option.
            body["think"] = False

        if request.json_mode:
            body["format"] = "json"

        payload = await self.request_json(
            "POST",
            f"{self.base_url}/api/chat",
            body=body,
        )

        message = payload.get("message") or {}
        content = message.get("content")

        if not isinstance(content, str) or not content.strip():
            done_reason = payload.get("done_reason")
            if done_reason == "length":
                raise ProviderError(
                    "Ollama returned empty content because generation reached "
                    "its token limit. The model may have exhausted its budget "
                    "before producing the response."
                )
            raise ProviderError(
                f"Ollama returned empty message content (done_reason={done_reason!r})."
            )

        return LLMResponse(
            provider=self.name,
            model=payload.get("model") or request.model,
            content=content,
            input_tokens=payload.get("prompt_eval_count"),
            output_tokens=payload.get("eval_count"),
            done_reason=payload.get("done_reason"),
        )


class OpenRouterProvider(HTTPProvider):
    name = "openrouter"
    base_url = "https://openrouter.ai/api/v1"

    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(settings, client)
        self.timeout_seconds = settings.openrouter_timeout_seconds

        if not settings.openrouter_api_key.strip():
            raise ProviderError("OpenRouter API key is not configured.")

        self.headers = {
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "Content-Type": "application/json",
        }

    async def list_models(self) -> list[ModelInfo]:
        payload = await self.request_json(
            "GET",
            f"{self.base_url}/models",
            headers=self.headers,
        )
        models = payload.get("data", [])

        if not isinstance(models, list):
            raise ProviderError("OpenRouter returned an invalid model list.")

        results = []
        for item in models:
            if not isinstance(item, dict) or not item.get("id"):
                continue

            pricing = item.get("pricing") or {}
            try:
                input_price = float(pricing["prompt"]) * 1_000_000
                output_price = float(pricing["completion"]) * 1_000_000
            except (KeyError, TypeError, ValueError):
                input_price = None
                output_price = None

            results.append(
                ModelInfo(
                    provider=self.name,
                    id=item["id"],
                    name=item.get("name") or item["id"],
                    context_length=item.get("context_length"),
                    input_price_per_million=input_price,
                    output_price_per_million=output_price,
                )
            )

        return results

    async def generate(self, request: LLMRequest) -> LLMResponse:
        body: dict[str, Any] = {
            "model": request.model,
            "messages": [message.model_dump() for message in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }

        if request.json_mode:
            body["response_format"] = {"type": "json_object"}

        payload = await self.request_json(
            "POST",
            f"{self.base_url}/chat/completions",
            headers=self.headers,
            body=body,
        )

        choices = payload.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise ProviderError("OpenRouter returned no completion choices.")

        message = choices[0].get("message") or {}
        content = message.get("content")

        if not isinstance(content, str):
            raise ProviderError("OpenRouter returned no message content.")

        usage = payload.get("usage") or {}

        return LLMResponse(
            provider=self.name,
            model=payload.get("model") or request.model,
            content=content,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            cost_usd=usage.get("cost"),
        )
