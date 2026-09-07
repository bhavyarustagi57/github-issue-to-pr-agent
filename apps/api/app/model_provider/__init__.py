"""Provider-neutral model contracts and the OpenAI adapter."""

from app.model_provider.contracts import (
    FunctionToolDefinition,
    ModelMessage,
    ModelRequestContent,
    ModelRole,
    ModelToolChoice,
    StructuredGenerationResult,
    StructuredModelRequest,
    ToolCallGenerationResult,
    ToolCallModelRequest,
)
from app.model_provider.errors import ProviderError, ProviderErrorCode
from app.model_provider.openai_adapter import OpenAIModelProvider
from app.model_provider.provider import ModelProvider

__all__ = [
    "FunctionToolDefinition",
    "ModelMessage",
    "ModelProvider",
    "ModelRequestContent",
    "ModelRole",
    "ModelToolChoice",
    "OpenAIModelProvider",
    "ProviderError",
    "ProviderErrorCode",
    "StructuredGenerationResult",
    "StructuredModelRequest",
    "ToolCallGenerationResult",
    "ToolCallModelRequest",
]
