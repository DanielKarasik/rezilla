import base64, json
from typing import Protocol
import httpx
from app.schemas import Category, VisionResult

SCHEMA = {"type":"object","properties":{"canonical_search_query":{"type":"string"},"category":{"type":"string","enum":["apparel","footwear","electronics","media","home_goods","collectibles","other"]},"detected_attributes":{"type":"array","items":{"type":"string"}},"confidence_score":{"type":"number","minimum":0,"maximum":1}},"required":["canonical_search_query","category","detected_attributes","confidence_score"],"additionalProperties":False}

class VisionProvider(Protocol):
    async def identify(self, image: bytes | None, hints: list[str], voice_note: str | None) -> VisionResult: ...

def normalize_identifier(value: str, hints: list[str]) -> VisionResult:
    query = ' '.join([value.strip(), *[h.strip() for h in hints if h.strip()]]).strip()
    return VisionResult(canonical_search_query=query[:120], category=Category.other,
                        detected_attributes=hints[:8], confidence_score=1.0)

class MockVision:
    async def identify(self, image, hints, voice_note):
        text = ' '.join([*hints, voice_note or '']).lower()
        category = Category.footwear if any(x in text for x in ('shoe','sneaker')) else Category.apparel if any(x in text for x in ('jacket','shirt','jeans')) else Category.other
        query = ' '.join(hints[:3]) or ('Item from photo' if image else voice_note or 'Unknown item')
        return VisionResult(canonical_search_query=query[:120], category=category,
                            detected_attributes=hints[:8], confidence_score=0.82 if image else 0.7)

class OpenAICompatibleVision:
    def __init__(self, base_url: str, api_key: str, model: str, client: httpx.AsyncClient):
        self.url, self.key, self.model, self.client = base_url.rstrip('/') + '/chat/completions', api_key, model, client
    async def identify(self, image, hints, voice_note):
        content = []
        if image:
            content.append({'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(image).decode()}})
        content.append({'type':'text','text':f"Identify the exact resale item. Use readable label text and OCR/SKU hints as evidence: {hints}. Normalize stylized capitalization and hashtags into ordinary searchable words. Include brand, model or product name, and product type when visible; do not add unsupported details. Defects/size notes: {voice_note or ''}. Return only the required concise JSON."})
        response = await self.client.post(self.url, headers={'Authorization':'Bearer '+self.key}, json={
            'model':self.model,'temperature':0,'max_tokens':99,
            'response_format':{'type':'json_schema','json_schema':{'name':'item','strict':True,'schema':SCHEMA}},
            'messages':[{'role':'user','content':content}]})
        response.raise_for_status()
        return VisionResult.model_validate(json.loads(response.json()['choices'][0]['message']['content']))
