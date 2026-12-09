from typing import Literal, Protocol

from pydantic import BaseModel, Field


class LLMMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class LLMRequest(BaseModel):
    model: str = Field(min_length=1, max_length=150)
    messages: list[LLMMessage] = Field(min_length=1)
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=2048, ge=1, le=32768)
    json_mode: bool = False


class LLMResponse(BaseModel):
    provider: str
    model: str
    content: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    done_reason: str | None = None


class ModelInfo(BaseModel):
    provider: str
    id: str
    name: str
    context_length: int | None = None
    input_price_per_million: float | None = None
    output_price_per_million: float | None = None


class ProviderStatus(BaseModel):
    provider: Literal["ollama", "openrouter"]
    configured: bool
    default_model: str | None = None


class LLMProvider(Protocol):
    name: str

    async def list_models(self) -> list[ModelInfo]: ...

    async def generate(self, request: LLMRequest) -> LLMResponse: ...


class ProviderError(Exception):
    """Raised when a model provider cannot complete a request."""
