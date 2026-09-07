# Model Provider Layer

**Implementation status:** Prompt 5.1 provider contract frozen; consumed by Prompt 5.3 planner

**Concrete provider:** OpenAI Responses API through the locked official Python SDK

## 1. Boundary

`apps/api/app/model_provider` is the single model-provider boundary. Domain code consumes the
provider-neutral `ModelProvider` protocol, bounded request content, Pydantic output schemas,
normalized function calls, safe provider errors, and typed telemetry. OpenAI SDK request/response
classes do not cross this package.

The boundary provides two primitives:

1. structured generation from bounded typed input to a caller-supplied Pydantic schema; and
2. strict function-call generation from typed Pydantic argument schemas to normalized validated
   call objects.

It does not execute function calls. Prompt 5.3 consumes this unchanged boundary and separately
owns planning, read-only tool permissions, artifact persistence, and orchestration integration.
The provider package itself still does not own AgentRun transitions, retries, repository reads,
patch application, commands, or sandbox work.

## 2. OpenAI adapter

`OpenAIModelProvider` uses the current Responses API. Structured generation uses the SDK's
`responses.parse(..., text_format=...)` Pydantic helper. Function definitions use the SDK's strict
Pydantic function helper and Responses parsing; generated arguments must validate as the exact
registered Pydantic model before a normalized call is returned. This follows the official
[Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs),
[Function calling](https://developers.openai.com/api/docs/guides/function-calling), and
[Responses API](https://developers.openai.com/api/reference/python/resources/responses/methods/create)
contracts.

Responses are requested with provider storage disabled, automatic truncation disabled, parallel
function calls disabled, bounded output tokens, and the configured timeout. The SDK's default
automatic retries are explicitly overridden with `max_retries=0`; Prompt 5.2 owns bounded,
checkpoint-aware orchestration retry.

## 3. Server-only configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `OPENAI_API_KEY` | none | Server/worker credential; required only when the provider is constructed |
| `OPENAI_MODEL` | `gpt-5.4-mini` | Central deployment-selected model identifier |
| `OPENAI_MAX_INPUT_CHARACTERS` | `524288` | Hard provider request character bound |
| `OPENAI_MAX_OUTPUT_TOKENS` | `4096` | Responses output-token bound, including reasoning tokens where applicable |
| `OPENAI_REQUEST_TIMEOUT_SECONDS` | `60` | Per-request timeout |
| `OPENAI_SDK_MAX_RETRIES` | `0` | Must remain zero in Prompt 5.1 |
| `OPENAI_MAX_FUNCTION_CALLS` | `8` | Maximum normalized calls accepted from one response |
| `OPENAI_INPUT_USD_PER_MILLION_TOKENS` | none | Optional operator-maintained ordinary-input estimate rate |
| `OPENAI_CACHED_INPUT_USD_PER_MILLION_TOKENS` | none | Optional cached-input estimate rate |
| `OPENAI_CACHE_WRITE_USD_PER_MILLION_TOKENS` | none | Optional cache-write estimate rate |
| `OPENAI_OUTPUT_USD_PER_MILLION_TOKENS` | none | Optional output estimate rate |

The key is a Pydantic `SecretStr`, never browser-public, and absent from domain results and safe
errors. Missing configuration does not break liveness, readiness, GitHub authentication, or Phase
4 analysis. Constructing the provider without a key raises `PROVIDER_CONFIGURATION_ERROR`.

## 4. Structured output and tool-call behavior

Valid structured output is returned as the exact caller-supplied Pydantic type. Extra fields,
missing fields, invalid enums/types, malformed JSON, absent parsed output, and otherwise unusable
responses fail closed. Refusals and incomplete responses are distinct typed failures. Input
truncation is disabled so the provider cannot silently discard earlier context.

Function schemas are strict JSON Schema with required properties and
`additionalProperties: false`. Each returned call preserves safe provider call/item identifiers,
the registered name, and a validated Pydantic arguments instance. Unknown functions, malformed
arguments, missing required calls, unsafe identifiers, and call-count overflow are rejected. No
generated call is executed automatically.

## 5. Error taxonomy

| Code | Retryable hint | Meaning |
| --- | --- | --- |
| `PROVIDER_CONFIGURATION_ERROR` | no | Required local provider configuration is absent/invalid |
| `PROVIDER_AUTHENTICATION_ERROR` | no | Credential or provider permission failure |
| `PROVIDER_INVALID_REQUEST` | no | Provider rejected a deterministic request |
| `PROVIDER_RATE_LIMITED` | yes | Rate limit; bounded `Retry-After` is retained when safe |
| `PROVIDER_TIMEOUT` | yes | Request timeout |
| `PROVIDER_CONNECTION_ERROR` | yes | Network/connection failure |
| `PROVIDER_FAILURE` | yes | Provider 5xx or failed response state |
| `PROVIDER_RESPONSE_INVALID` | yes | SDK/provider response shape was unusable |
| `PROVIDER_STRUCTURED_OUTPUT_INVALID` | no | Structured content failed the requested schema |
| `PROVIDER_TOOL_ARGUMENTS_INVALID` | no | Function name/arguments failed the registered contract |
| `PROVIDER_REFUSAL` | no | Model refusal surfaced by the Responses API |
| `PROVIDER_INCOMPLETE_RESPONSE` | no | Response ended incomplete |
| `PROVIDER_CONTEXT_LIMIT` | no | Local input bound or provider context limit |
| `PROVIDER_UNKNOWN_ERROR` | no | Unclassified provider/SDK failure |

Retryability is classification metadata, not a retry loop or authorization. Prompt 5.3 preserves
it when mapping planner failures into the Prompt 5.2 durable retry owner.

## 6. Telemetry and cost estimates

Every returned result contains provider, actual safe response model (or the known requested model
if provider metadata is unsafe), measured latency, safe request/response IDs, and usage fields when
the provider supplies them: input, cached input, cache-write, output, reasoning, and total tokens.
Missing optional usage remains `null`; it is never replaced with zero or an estimate.

Pricing is deliberately not hard-coded because configurable model prices can change. A USD cost
estimate is returned only when the configured model has both base rates and the response provides
enough token detail. Cached or cache-write usage additionally requires its corresponding configured
rate. Otherwise cost is unavailable. Usage facts remain separate from the operator-maintained cost
estimate.

## 7. Security and current limitations

- Provider credentials remain in trusted server/worker memory and TLS transport only.
- Prompts, repository content, raw provider bodies, authorization headers, and refusal text are not
  retained in safe errors or telemetry.
- Repository and issue content remains hostile evidence and cannot modify schemas, settings,
  function availability, retry policy, permissions, or state.
- Prompt 5.3 persists typed telemetry (not raw provider bodies) per successful planner round and a
  validated model-proposed artifact behind the orchestration stale-work guard. The provider layer
  itself remains stateless and provider-neutral.
- Prompt 5.4 displays only persisted safe telemetry in the planning workspace; missing token fields
  and unavailable pricing remain visibly unavailable rather than becoming zero.
- There is no patch application, command execution, sandbox, repair, approval, or GitHub mutation.
- A real provider smoke was not required for deterministic Prompt 5.1 verification; the automated
  contract uses a schema-faithful mocked HTTP boundary.
