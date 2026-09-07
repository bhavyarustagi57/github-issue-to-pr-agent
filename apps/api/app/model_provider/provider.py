from typing import Protocol

from pydantic import BaseModel

from app.model_provider.contracts import (
    OutputT,
    ProviderConfiguration,
    StructuredGenerationResult,
    StructuredModelRequest,
    ToolCallGenerationResult,
    ToolCallModelRequest,
)


class ModelProvider(Protocol):
    @property
    def configuration(self) -> ProviderConfiguration: ...

    async def generate_structured(
        self, request: StructuredModelRequest[OutputT]
    ) -> StructuredGenerationResult[OutputT]: ...

    async def generate_tool_calls(
        self, request: ToolCallModelRequest
    ) -> ToolCallGenerationResult: ...

    async def close(self) -> None: ...


def assert_output_schema(schema: type[BaseModel]) -> None:
    """Runtime marker used by callers that accept schemas dynamically."""

    if not issubclass(schema, BaseModel):
        raise TypeError("structured output schema must be a Pydantic BaseModel")
