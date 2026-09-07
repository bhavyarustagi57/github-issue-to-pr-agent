from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field


class ProviderName(StrEnum):
    OPENAI = "openai"


class ModelRole(StrEnum):
    DEVELOPER = "developer"
    USER = "user"


class ModelToolChoice(StrEnum):
    AUTO = "auto"
    REQUIRED = "required"


class ModelMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: ModelRole
    content: str = Field(min_length=1, max_length=262_144)


class ModelRequestContent(BaseModel):
    """Bounded provider input; repository and issue text remains untrusted data."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    instructions: str = Field(min_length=1, max_length=65_536)
    messages: tuple[ModelMessage, ...] = Field(min_length=1, max_length=64)

    @property
    def character_count(self) -> int:
        return len(self.instructions) + sum(len(message.content) for message in self.messages)


class ModelUsage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_tokens: int | None = Field(default=None, ge=0)
    cached_input_tokens: int | None = Field(default=None, ge=0)
    cache_write_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class CostEstimate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    amount_usd: Decimal = Field(ge=0)
    pricing_source: Literal["configured_environment"] = "configured_environment"


class ProviderTelemetry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: ProviderName
    model: str = Field(min_length=1, max_length=128)
    latency_ms: int = Field(ge=0)
    request_id: str | None = Field(default=None, max_length=255)
    response_id: str | None = Field(default=None, max_length=255)
    usage: ModelUsage
    estimated_cost: CostEstimate | None = None


class ProviderConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: ProviderName
    model: str
    max_input_characters: int = Field(ge=1)
    max_output_tokens: int = Field(ge=1)
    request_timeout_seconds: float = Field(gt=0)
    sdk_max_retries: Literal[0] = 0
    max_function_calls: int = Field(ge=1)
    store_provider_responses: Literal[False] = False


OutputT = TypeVar("OutputT", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class StructuredModelRequest[T: BaseModel]:
    content: ModelRequestContent
    output_schema: type[T]


@dataclass(frozen=True, slots=True)
class StructuredGenerationResult[T: BaseModel]:
    output: T
    telemetry: ProviderTelemetry


@dataclass(frozen=True, slots=True)
class FunctionToolDefinition:
    name: str
    description: str
    arguments_schema: type[BaseModel]

    def __post_init__(self) -> None:
        if (
            not self.name
            or len(self.name) > 64
            or not all(character.isalnum() or character in "_-" for character in self.name)
        ):
            raise ValueError("function tool name must be 1-64 safe characters")
        if not self.description or len(self.description) > 1_024:
            raise ValueError("function tool description must be 1-1024 characters")


@dataclass(frozen=True, slots=True)
class ToolCallModelRequest:
    content: ModelRequestContent
    tools: tuple[FunctionToolDefinition, ...]
    tool_choice: ModelToolChoice = ModelToolChoice.REQUIRED

    def __post_init__(self) -> None:
        if not self.tools or len(self.tools) > 32:
            raise ValueError("tool requests require 1-32 definitions")
        names = [tool.name for tool in self.tools]
        if len(names) != len(set(names)):
            raise ValueError("tool names must be unique")


@dataclass(frozen=True, slots=True)
class NormalizedFunctionCall:
    call_id: str
    name: str
    arguments: BaseModel
    provider_item_id: str | None = None


@dataclass(frozen=True, slots=True)
class ToolCallGenerationResult:
    calls: tuple[NormalizedFunctionCall, ...]
    telemetry: ProviderTelemetry
