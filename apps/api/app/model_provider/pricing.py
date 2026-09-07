from collections.abc import Mapping
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.model_provider.contracts import CostEstimate, ModelUsage

ONE_MILLION = Decimal(1_000_000)


class ModelPricing(BaseModel):
    """Operator-supplied USD rates; no mutable provider price is hard-coded."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_usd_per_million_tokens: Decimal = Field(ge=0)
    output_usd_per_million_tokens: Decimal = Field(ge=0)
    cached_input_usd_per_million_tokens: Decimal | None = Field(default=None, ge=0)
    cache_write_usd_per_million_tokens: Decimal | None = Field(default=None, ge=0)


class PricingCatalog:
    def __init__(self, prices: Mapping[str, ModelPricing] | None = None) -> None:
        self._prices = dict(prices or {})

    def estimate(self, model: str, usage: ModelUsage) -> CostEstimate | None:
        pricing = self._prices.get(model)
        if pricing is None or usage.input_tokens is None or usage.output_tokens is None:
            return None

        cached = usage.cached_input_tokens
        cache_write = usage.cache_write_tokens
        if cached is None or cache_write is None:
            return None
        if cached > 0 and pricing.cached_input_usd_per_million_tokens is None:
            return None
        if cache_write > 0 and pricing.cache_write_usd_per_million_tokens is None:
            return None
        ordinary_input = usage.input_tokens - cached - cache_write
        if ordinary_input < 0:
            return None

        amount = (
            Decimal(ordinary_input) * pricing.input_usd_per_million_tokens
            + Decimal(cached)
            * (pricing.cached_input_usd_per_million_tokens or pricing.input_usd_per_million_tokens)
            + Decimal(cache_write)
            * (pricing.cache_write_usd_per_million_tokens or pricing.input_usd_per_million_tokens)
            + Decimal(usage.output_tokens) * pricing.output_usd_per_million_tokens
        ) / ONE_MILLION
        return CostEstimate(amount_usd=amount)
