from typing import Literal
from pydantic import BaseModel, Field, model_validator, ConfigDict


ValuationSource = Literal['sold_api', 'sold_cache', 'active_gate_skip', 'active_fallback', 'active_only', 'none']
ConfidenceReason = Literal['sold_comps', 'provisional_sold', 'active_gate', 'active_fallback',
                          'stale_sold_cache', 'identity_unconfirmed', 'no_comps', 'active_only']
SoldLookupOutcome = Literal['not_attempted', 'cache_hit', 'sold_api_success', 'no_match',
                            'rate_limited', 'timeout', 'unavailable', 'invalid_response']
ActiveGateStatus = Literal['not_run', 'eligible', 'skip_low_margin', 'insufficient_active_data']


class SoldIdentity(BaseModel):
    gtin: str | None = None
    canonical_query: str = Field(min_length=1, max_length=180)
    brand: str | None = None
    model: str | None = None
    key_variant: str | None = None


class CompSale(BaseModel):
    title: str = Field(min_length=1)
    price_cents: int = Field(gt=0)
    condition: str | None = None
    url: str | None = None
    sold_at: str | None = None
    sale_id: str | None = None


class SoldCompsBatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    items: list[CompSale] = Field(max_length=20)
    provider: Literal['soldcomps.io'] = 'soldcomps.io'
    fetched_at: str


class ActiveGateSummary(BaseModel):
    status: ActiveGateStatus
    eligible_active_count: int = Field(ge=0)
    active_floor_delivered: float | None = None
    active_p25_delivered: float | None = None
    active_median_delivered: float | None = None
    active_p75_delivered: float | None = None
    active_to_sold_factor: float = Field(gt=0, le=1)
    conservative_sale_estimate: float | None = None
    optimistic_profit_ceiling: float | None = None
    reason: Literal['insufficient_active_data', 'optimistic_margin_below_goal',
                    'active_margin_clears_goal', 'identity_unconfirmed']


class OCRHint(BaseModel):
    text: str = Field(min_length=1, max_length=180)
    type: str = Field(default='raw', pattern='^(model|brand|part|rn|isbn|raw)$')
    confidence: float = Field(ge=0, le=1)
    region: str = Field(default='unknown', pattern='^(foreground|label|frame|unknown)$')
    group: int = Field(default=0, ge=0, le=19)
    line: int = Field(default=0, ge=0, le=19)


class VisualHint(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    confidence: float = Field(ge=0, le=1)


class ScanListing(BaseModel):
    id: str
    title: str
    condition: str = 'Unknown'
    price_cents: int = Field(gt=0)
    url: str | None = None
    image: str | None = None
    sold_at: str | None = None


class ConditionOption(BaseModel):
    condition: str
    comp_count: int = 0
    p25: float | None = None
    median: float | None = None
    p75: float | None = None
    pricing_basis: str = 'active_asking'
    valuation_source: ValuationSource = 'none'
    confidence_reason: ConfidenceReason = 'no_comps'
    cache_age_seconds: int | None = Field(default=None, ge=0)
    low_confidence: bool = False
    estimated_sale_price: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class ScanInput(BaseModel):
    image_base64: str | None = None
    retry_image_base64: str | None = None
    search_query: str | None = Field(default=None, max_length=180)
    barcodes: list[str] = Field(default_factory=list, max_length=8)
    ocr: list[OCRHint] = Field(default_factory=list, max_length=20)
    visual_labels: list[VisualHint] = Field(default_factory=list, max_length=8)
    condition: str = Field(default='used', pattern='^(used|new|open box|refurbished)$')
    condition_reserve: float = Field(default=0, ge=0, le=100000)
    purchase_price: float | None = Field(default=None, ge=0)
    platform_fee_pct: float = Field(default=0.1325, ge=0, lt=1)
    fixed_fee: float = Field(default=0.40, ge=0)
    est_shipping: float = Field(default=8.0, ge=0)
    target_roi_pct: float = Field(default=0.50, ge=0, le=10)
    target_profit_usd: float = Field(default=0, ge=0, le=100000)

    @model_validator(mode='after')
    def has_input(self):
        if self.retry_image_base64 and not self.image_base64:
            raise ValueError('A retry image requires a primary image.')
        if not (self.image_base64 or self.barcodes or self.ocr or (self.search_query and self.search_query.strip())):
            raise ValueError('Provide an image, barcode, OCR text, or search query.')
        return self


class ScanDecision(BaseModel):
    title: str | None
    verdict: str | None
    identity_level: str = Field(default='none', pattern='^(none|gtin|model|query|ocr|visual|category)$')
    identity_confirmed: bool = False
    condition_reserve: float = Field(default=0, ge=0)
    pricing_basis: str = 'active_asking'
    confidence: float = Field(ge=0, le=1)
    low_confidence: bool
    comp_count: int = 0
    p25: float | None = None
    median: float | None = None
    p75: float | None = None
    max_buy_price: float | None = None
    estimated_profit: float | None = None
    fallback_invoked: bool = False
    elapsed_ms: int = 0
    listings: list[ScanListing] = Field(default_factory=list)
    sold_listings: list[ScanListing] = Field(default_factory=list)
    condition_options: list[ConditionOption] = Field(default_factory=list)
    valuation_source: ValuationSource = 'none'
    confidence_reason: ConfidenceReason = 'no_comps'
    active_gate: ActiveGateSummary | None = None
    cache_age_seconds: int | None = Field(default=None, ge=0)
    estimated_sale_price: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    sold_lookup_outcome: SoldLookupOutcome = 'not_attempted'


class ScanEnvelope(BaseModel):
    scan_id: str
    result: ScanDecision
