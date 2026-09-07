from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from typing import Literal, TypeVar, cast

import openai
from openai import AsyncOpenAI
from openai.types.responses import (
    ParsedResponseFunctionToolCall,
    Response,
    ResponseInputParam,
)
from pydantic import ValidationError

from app.core.config import Settings
from app.model_provider.contracts import (
    ModelRequestContent,
    ModelToolChoice,
    ModelUsage,
    NormalizedFunctionCall,
    OutputT,
    ProviderConfiguration,
    ProviderName,
    ProviderTelemetry,
    StructuredGenerationResult,
    StructuredModelRequest,
    ToolCallGenerationResult,
    ToolCallModelRequest,
)
from app.model_provider.errors import ProviderError, ProviderErrorCode
from app.model_provider.pricing import ModelPricing, PricingCatalog

ResponseT = TypeVar("ResponseT", bound=Response)


class OpenAIModelProvider:
    """OpenAI Responses API adapter behind the provider-neutral model boundary."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: AsyncOpenAI | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        if settings.openai_api_key is None:
            raise ProviderError(ProviderErrorCode.CONFIGURATION)
        self._settings = settings
        self._clock = clock
        self._owned_client = client is None
        self._client = client or AsyncOpenAI(
            api_key=settings.openai_api_key.get_secret_value(),
            timeout=settings.openai_request_timeout_seconds,
            max_retries=settings.openai_sdk_max_retries,
        )
        self._pricing = self._pricing_catalog(settings)
        self._configuration = ProviderConfiguration(
            provider=ProviderName.OPENAI,
            model=settings.openai_model,
            max_input_characters=settings.openai_max_input_characters,
            max_output_tokens=settings.openai_max_output_tokens,
            request_timeout_seconds=settings.openai_request_timeout_seconds,
            sdk_max_retries=0,
            max_function_calls=settings.openai_max_function_calls,
            store_provider_responses=False,
        )

    @property
    def configuration(self) -> ProviderConfiguration:
        return self._configuration

    async def close(self) -> None:
        if self._owned_client:
            await self._client.close()

    async def generate_structured(
        self, request: StructuredModelRequest[OutputT]
    ) -> StructuredGenerationResult[OutputT]:
        self._validate_input(request.content.character_count)
        response, latency_ms = await self._perform(
            self._client.responses.parse(
                model=self._settings.openai_model,
                instructions=request.content.instructions,
                input=self._input(request.content),
                text_format=request.output_schema,
                max_output_tokens=self._settings.openai_max_output_tokens,
                parallel_tool_calls=False,
                store=False,
                truncation="disabled",
            ),
            validation_code=ProviderErrorCode.STRUCTURED_OUTPUT_INVALID,
        )
        self._ensure_completed(response)
        self._reject_refusal(response)
        parsed = response.output_parsed
        if parsed is None or not isinstance(parsed, request.output_schema):
            raise ProviderError(ProviderErrorCode.STRUCTURED_OUTPUT_INVALID)
        return StructuredGenerationResult(
            output=parsed,
            telemetry=self._telemetry(response, latency_ms),
        )

    async def generate_tool_calls(self, request: ToolCallModelRequest) -> ToolCallGenerationResult:
        self._validate_input(request.content.character_count)
        definitions = {definition.name: definition for definition in request.tools}
        tools = [
            openai.pydantic_function_tool(
                definition.arguments_schema,
                name=definition.name,
                description=definition.description,
            )
            for definition in request.tools
        ]
        tool_choice: Literal["auto", "required"] = (
            "required" if request.tool_choice is ModelToolChoice.REQUIRED else "auto"
        )
        response, latency_ms = await self._perform(
            self._client.responses.parse(
                model=self._settings.openai_model,
                instructions=request.content.instructions,
                input=self._input(request.content),
                tools=tools,
                tool_choice=tool_choice,
                max_output_tokens=self._settings.openai_max_output_tokens,
                parallel_tool_calls=False,
                store=False,
                truncation="disabled",
            ),
            validation_code=ProviderErrorCode.TOOL_ARGUMENTS_INVALID,
        )
        self._ensure_completed(response)
        self._reject_refusal(response)

        calls: list[NormalizedFunctionCall] = []
        for item in response.output:
            if not isinstance(item, ParsedResponseFunctionToolCall):
                continue
            definition = definitions.get(item.name)
            arguments = item.parsed_arguments
            if definition is None or not isinstance(arguments, definition.arguments_schema):
                raise ProviderError(ProviderErrorCode.TOOL_ARGUMENTS_INVALID)
            call_id = self._safe_identifier(item.call_id)
            if call_id is None:
                raise ProviderError(ProviderErrorCode.RESPONSE_INVALID)
            calls.append(
                NormalizedFunctionCall(
                    call_id=call_id,
                    name=definition.name,
                    arguments=arguments,
                    provider_item_id=self._safe_identifier(item.id),
                )
            )

        if len(calls) > self._settings.openai_max_function_calls:
            raise ProviderError(ProviderErrorCode.RESPONSE_INVALID)
        if request.tool_choice.value == "required" and not calls:
            raise ProviderError(ProviderErrorCode.TOOL_ARGUMENTS_INVALID)
        return ToolCallGenerationResult(
            calls=tuple(calls),
            telemetry=self._telemetry(response, latency_ms),
        )

    def _input(self, content: ModelRequestContent) -> ResponseInputParam:
        return cast(
            ResponseInputParam,
            [
                {"role": message.role.value, "content": message.content}
                for message in content.messages
            ],
        )

    async def _perform(
        self,
        call: Awaitable[ResponseT],
        *,
        validation_code: ProviderErrorCode,
    ) -> tuple[ResponseT, int]:
        started = self._clock()
        try:
            response = await call
        except ProviderError:
            raise
        except (ValidationError, json.JSONDecodeError) as exc:
            raise ProviderError(validation_code) from exc
        except Exception as exc:
            raise self._normalize_exception(exc) from exc
        latency_ms = max(0, round((self._clock() - started) * 1_000))
        return response, latency_ms

    def _telemetry(self, response: Response, latency_ms: int) -> ProviderTelemetry:
        usage = response.usage
        input_details = None if usage is None else getattr(usage, "input_tokens_details", None)
        output_details = None if usage is None else getattr(usage, "output_tokens_details", None)
        try:
            normalized_usage = ModelUsage(
                input_tokens=None if usage is None else getattr(usage, "input_tokens", None),
                cached_input_tokens=(
                    None if input_details is None else getattr(input_details, "cached_tokens", None)
                ),
                cache_write_tokens=(
                    None
                    if input_details is None
                    else getattr(input_details, "cache_write_tokens", None)
                ),
                output_tokens=None if usage is None else getattr(usage, "output_tokens", None),
                reasoning_tokens=(
                    None
                    if output_details is None
                    else getattr(output_details, "reasoning_tokens", None)
                ),
                total_tokens=None if usage is None else getattr(usage, "total_tokens", None),
            )
            response_model = (
                self._safe_model(getattr(response, "model", None)) or self._settings.openai_model
            )
            return ProviderTelemetry(
                provider=ProviderName.OPENAI,
                model=response_model,
                latency_ms=latency_ms,
                request_id=self._safe_identifier(getattr(response, "_request_id", None)),
                response_id=self._safe_identifier(getattr(response, "id", None)),
                usage=normalized_usage,
                estimated_cost=self._pricing.estimate(response_model, normalized_usage),
            )
        except ValidationError as exc:
            raise ProviderError(ProviderErrorCode.RESPONSE_INVALID) from exc

    @staticmethod
    def _pricing_catalog(settings: Settings) -> PricingCatalog:
        if (
            settings.openai_input_usd_per_million_tokens is None
            or settings.openai_output_usd_per_million_tokens is None
        ):
            return PricingCatalog()
        return PricingCatalog(
            {
                settings.openai_model: ModelPricing(
                    input_usd_per_million_tokens=(settings.openai_input_usd_per_million_tokens),
                    cached_input_usd_per_million_tokens=(
                        settings.openai_cached_input_usd_per_million_tokens
                    ),
                    cache_write_usd_per_million_tokens=(
                        settings.openai_cache_write_usd_per_million_tokens
                    ),
                    output_usd_per_million_tokens=(settings.openai_output_usd_per_million_tokens),
                )
            }
        )

    def _validate_input(self, character_count: int) -> None:
        if character_count > self._settings.openai_max_input_characters:
            raise ProviderError(ProviderErrorCode.CONTEXT_LIMIT)

    @staticmethod
    def _ensure_completed(response: Response) -> None:
        if response.status == "incomplete":
            raise ProviderError(ProviderErrorCode.INCOMPLETE)
        if response.status != "completed":
            raise ProviderError(ProviderErrorCode.PROVIDER_FAILURE)

    @staticmethod
    def _reject_refusal(response: Response) -> None:
        for output in response.output:
            if output.type != "message":
                continue
            if any(content.type == "refusal" for content in output.content):
                raise ProviderError(ProviderErrorCode.REFUSAL)

    @staticmethod
    def _normalize_exception(exc: Exception) -> ProviderError:
        request_id = OpenAIModelProvider._safe_identifier(getattr(exc, "request_id", None))
        retry_after = OpenAIModelProvider._retry_after(exc)
        if isinstance(exc, openai.APITimeoutError):
            return ProviderError(ProviderErrorCode.TIMEOUT, request_id=request_id)
        if isinstance(exc, openai.APIConnectionError):
            return ProviderError(ProviderErrorCode.CONNECTION, request_id=request_id)
        if isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError)):
            return ProviderError(ProviderErrorCode.AUTHENTICATION, request_id=request_id)
        if isinstance(exc, openai.RateLimitError):
            return ProviderError(
                ProviderErrorCode.RATE_LIMITED,
                request_id=request_id,
                retry_after_seconds=retry_after,
            )
        if isinstance(exc, openai.APIResponseValidationError):
            return ProviderError(ProviderErrorCode.RESPONSE_INVALID, request_id=request_id)
        if isinstance(exc, openai.APIStatusError):
            if exc.status_code == 413 or getattr(exc, "code", None) == "context_length_exceeded":
                return ProviderError(ProviderErrorCode.CONTEXT_LIMIT, request_id=request_id)
            if exc.status_code >= 500:
                return ProviderError(
                    ProviderErrorCode.PROVIDER_FAILURE,
                    request_id=request_id,
                    retry_after_seconds=retry_after,
                )
            return ProviderError(ProviderErrorCode.INVALID_REQUEST, request_id=request_id)
        if isinstance(exc, openai.OpenAIError):
            return ProviderError(ProviderErrorCode.UNKNOWN, request_id=request_id)
        return ProviderError(ProviderErrorCode.UNKNOWN)

    @staticmethod
    def _retry_after(exc: Exception) -> int | None:
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", None)
        if headers is None:
            return None
        raw = headers.get("retry-after")
        try:
            return None if raw is None else max(0, min(int(raw), 86_400))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _safe_identifier(value: object) -> str | None:
        if not isinstance(value, str) or not 1 <= len(value) <= 255:
            return None
        if any(ord(character) < 32 or ord(character) > 126 for character in value):
            return None
        return value

    @staticmethod
    def _safe_model(value: object) -> str | None:
        if not isinstance(value, str) or not 1 <= len(value) <= 128:
            return None
        if not all(character.isalnum() or character in "._:-" for character in value):
            return None
        return value
