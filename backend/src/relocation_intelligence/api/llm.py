from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from relocation_intelligence.config.settings import get_settings
from relocation_intelligence.infrastructure.llm.contracts import (
    ModelInfo,
    ProviderError,
    ProviderStatus,
)
from relocation_intelligence.infrastructure.llm.factory import get_provider

router = APIRouter(prefix="/llm", tags=["llm"])

ProviderName = Literal["ollama", "openrouter"]


@router.get("/providers", response_model=list[ProviderStatus])
def list_providers() -> list[ProviderStatus]:
    settings = get_settings()

    return [
        ProviderStatus(
            provider="ollama",
            configured=True,
            default_model=settings.ollama_model or None,
        ),
        ProviderStatus(
            provider="openrouter",
            configured=bool(settings.openrouter_api_key.strip()),
            default_model=settings.openrouter_model or None,
        ),
    ]


@router.get("/models", response_model=list[ModelInfo])
async def list_models(
    provider: Annotated[ProviderName | None, Query()] = None,
) -> list[ModelInfo]:
    try:
        selected_provider = get_provider(provider)
        return await selected_provider.list_models()
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
