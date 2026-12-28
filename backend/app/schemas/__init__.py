from enum import StrEnum
from pydantic import BaseModel, Field, model_validator


class Category(StrEnum):
    apparel = 'apparel'
    footwear = 'footwear'
    electronics = 'electronics'
    media = 'media'
    home_goods = 'home_goods'
    collectibles = 'collectibles'
    other = 'other'


class Verdict(StrEnum):
    strong_buy = 'STRONG_BUY'
    marginal = 'MARGINAL'
    pass_item = 'PASS'
    pending = 'PENDING'
    unavailable = 'UNAVAILABLE'


class ScanRequest(BaseModel):
    image_base64: str | None = None
    barcode: str | None = None
    sku: str | None = None
    ocr_hints: list[str] = Field(default_factory=list)
    voice_note: str | None = None
    purchase_price: float | None = Field(default=None, ge=0)
    t_capture_ms: float | None = Field(default=None, ge=0)
    t_upload_ms: float | None = Field(default=None, ge=0)

    @model_validator(mode='after')
    def has_input(self):
        if not (self.image_base64 or self.barcode or self.sku or self.ocr_hints):
            raise ValueError('Provide an image or an item identifier/hint.')
        return self


class VisionResult(BaseModel):
    canonical_search_query: str
    category: Category
    detected_attributes: list[str] = Field(default_factory=list)
    confidence_score: float = Field(ge=0, le=1)


class CompItem(BaseModel):
    title: str
    price: float = Field(ge=0)
    url: str | None = None
    condition: str | None = None
    sold_at: str | None = None
    sale_id: str | None = None


class CompsResult(BaseModel):
    sold: list[CompItem] = Field(default_factory=list)
    active: list[CompItem] = Field(default_factory=list)
    source: str = 'mock'
    cached: bool = False


class Timings(BaseModel):
    t_capture: float = 0
    t_upload: float = 0
    t_vision: float = 0
    t_comps: float = 0
    t_tts: float = 0
    t_total: float = 0


class HUDCard(BaseModel):
    headline: str
    verdict: Verdict
    median_sold: float | None = None
    sell_through_pct: float | None = None
    max_buy_price: float | None = None
    net_profit: float | None = None
    save_id: str | None = None


class ScanResponse(BaseModel):
    item: VisionResult
    sold_count: int
    active_count: int
    hud: HUDCard
    spoken_text: str
    audio_base64: str | None = None
    timings: Timings
