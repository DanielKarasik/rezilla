from typing import Protocol
from app.schemas import VisionResult


class VisionFallbackProvider(Protocol):
    async def identify(self, image: bytes, ocr_text: list[str]) -> VisionResult | None: ...


class NoOpVisionFallback:
    async def identify(self, image: bytes, ocr_text: list[str]) -> VisionResult | None:
        return None
