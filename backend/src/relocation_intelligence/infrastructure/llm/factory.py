from typing import Literal

import httpx

from relocation_intelligence.config.settings import Settings, get_settings
from relocation_intelligence.infrastructure.llm.contracts import (
    LLMProvider,
    ProviderError,
)
from relocation_intelligence.infrastructure.llm.providers import (
    OllamaProvider,
    OpenRouterProvider,
)

ProviderName = Literal["ollama", "openrouter"]


def get_provider(
    provider_name: ProviderName | None = None,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> LLMProvider:
    configuration = settings or get_settings()
    selected = provider_name or configuration.llm_provider

    if selected == "ollama":
        return OllamaProvider(configuration, client)

    if selected == "openrouter":
        return OpenRouterProvider(configuration, client)

    raise ProviderError(f"Unsupported LLM provider: {selected}")
