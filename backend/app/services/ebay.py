from typing import Protocol
from app.services.comps import EbayBrowse


class EbaySearchProvider(Protocol):
    async def by_gtin(self, gtin: str) -> list[dict]: ...
    async def by_keywords(self, query: str) -> list[dict]: ...
    async def by_image(self, image: bytes) -> list[dict]: ...


class BrowseEbayProvider:
    def __init__(self, browse: EbayBrowse): self.browse = browse
    async def by_gtin(self, gtin: str): return await self.browse.by_gtin(gtin)
    async def by_keywords(self, query: str): return await self.browse.by_keywords(query)
    async def by_image(self, image: bytes): return await self.browse.by_image(image)


class MockEbayProvider:
    def _rows(self, query: str):
        return [{'itemId': f'mock-{i}', 'title': f'{query} comparable {i}',
                 'condition': 'Used', 'price': {'value': str(v), 'currency': 'USD'},
                 'itemWebUrl': None} for i, v in enumerate((28, 30, 32, 34, 36), 1)]
    async def by_gtin(self, gtin: str): return self._rows(f'GTIN {gtin}')
    async def by_keywords(self, query: str): return self._rows(query)
    async def by_image(self, image: bytes): return self._rows('Visual item')
