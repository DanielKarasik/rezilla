import asyncio, base64, time, unicodedata, hashlib, json, math
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from typing import Protocol
from urllib.parse import quote
import httpx
from app.schemas import CompItem, CompsResult
from app.schemas.scan import SoldIdentity, CompSale, SoldCompsBatch
from app.services.cache import TTLCache


class SoldCompsError(Exception):
    """Safe provider failure; intentionally excludes response bodies and credentials."""


class SoldCompsRateLimited(SoldCompsError):
    def __init__(self, retry_after_seconds: int | None = None):
        self.retry_after_seconds = retry_after_seconds


class SoldCompsTimeout(SoldCompsError): pass
class SoldCompsUnavailable(SoldCompsError): pass
class SoldCompsInvalidResponse(SoldCompsError): pass


@dataclass(frozen=True)
class SoldCacheLookup:
    items: list[CompItem]
    source: str
    cache_age_seconds: int | None
    outcome: str


def _normalized_identity_part(value: str | None) -> str:
    value = unicodedata.normalize('NFKD', value or '').encode('ascii', 'ignore').decode().casefold()
    return ' '.join(''.join(char if char.isalnum() else ' ' for char in value).split())


def _valid_gtin14(value: str | None) -> str | None:
    if not value or not value.isascii() or not value.isdigit() or len(value) not in (8, 12, 13, 14):
        return None
    digits = value.zfill(14)
    data, check = digits[:-1], int(digits[-1])
    expected = (10 - sum(int(digit) * (3 if index % 2 == 0 else 1)
                         for index, digit in enumerate(reversed(data))) % 10) % 10
    return digits if check == expected else None


def sold_cache_key(identity: SoldIdentity) -> str:
    gtin = _valid_gtin14(identity.gtin)
    if gtin:
        return f'sold-cache:v2:EBAY_US:gtin:{gtin}'
    structured = {
        'brand': _normalized_identity_part(identity.brand),
        'model': _normalized_identity_part(identity.model),
        'key_variant': _normalized_identity_part(identity.key_variant),
    }
    if not structured['brand'] or not structured['model']:
        structured = {'canonical_query': _normalized_identity_part(identity.canonical_query)}
    canonical = json.dumps(structured, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf-8')
    return 'sold-cache:v2:EBAY_US:name:' + hashlib.sha256(canonical).hexdigest()

class CompsProvider(Protocol):
    async def get_comps(self, query: str) -> CompsResult: ...


class SoldCompsProvider(Protocol):
    async def search_identity(self, identity: SoldIdentity, *, market: str = 'EBAY_US',
                              limit: int = 20) -> SoldCompsBatch: ...

class MockComps:
    async def get_comps(self, query: str) -> CompsResult:
        prices = [115,118,120,122,125,128,130,133,136,140]
        return CompsResult(sold=[CompItem(title=query,price=p) for p in prices],
                           active=[CompItem(title=query,price=p) for p in [135,145,155]],source='fixture')

class EbayBrowse:
    def __init__(self, client: httpx.AsyncClient, client_id: str, secret: str):
        self.client,self.client_id,self.secret=client,client_id,secret
        self._token=None;self._expires=0
    async def _auth(self):
        if self._token and time.monotonic()<self._expires:return self._token
        auth=base64.b64encode(f'{self.client_id}:{self.secret}'.encode()).decode()
        response=await self.client.post('https://api.ebay.com/identity/v1/oauth2/token',headers={'Authorization':'Basic '+auth},data={'grant_type':'client_credentials','scope':'https://api.ebay.com/oauth/api_scope'})
        response.raise_for_status();data=response.json();self._token=data['access_token'];self._expires=time.monotonic()+max(1,data.get('expires_in',7200)-60);return self._token
    async def _search(self, path: str, query: str='', image: bytes|None=None, gtin: str|None=None):
        headers={'Authorization':'Bearer '+await self._auth(),'X-EBAY-C-MARKETPLACE-ID':'EBAY_US'}
        params={'limit':20,'filter':'buyingOptions:{FIXED_PRICE},itemLocationCountry:US'}
        if gtin:params['gtin']=gtin
        elif query:params['q']=query
        kwargs={'headers':headers,'params':params}
        if image is not None:headers['Content-Type']='application/json';kwargs.update(json={'image':base64.b64encode(image).decode()})
        response=await self.client.request('POST' if image is not None else 'GET','https://api.ebay.com/buy/browse/v1/item_summary/'+path,**kwargs);response.raise_for_status()
        data=response.json();return data.get('itemSummaries',[])
    async def by_gtin(self, gtin: str):return await self._search('search',gtin=gtin)
    async def by_keywords(self, query: str):return await self._search('search',query=query)
    async def by_image(self, image: bytes):return await self._search('search_by_image',image=image)
    async def active(self, query: str) -> list[CompItem]:
        data=await self.by_keywords(query)
        return [CompItem(title=x['title'],price=float(x['price']['value']),url=x.get('itemWebUrl')) for x in data if x.get('price',{}).get('currency')=='USD']

class SoldCompsHTTP:
    def __init__(self,client:httpx.AsyncClient,url:str,key:str,limit:int=20):
        self.client,self.url,self.key,self.limit=client,url,key,min(limit,20)
        self._cooldown_until = 0.0

    async def search(self,query:str)->list[CompItem]:
        batch = await self.search_identity(SoldIdentity(canonical_query=query))
        return [CompItem(title=item.title, price=item.price_cents / 100, url=item.url,
                         condition=item.condition, sold_at=item.sold_at, sale_id=item.sale_id)
                for item in batch.items]

    async def search_identity(self, identity: SoldIdentity, *, market: str = 'EBAY_US',
                              limit: int = 20) -> SoldCompsBatch:
        if market != 'EBAY_US':
            raise SoldCompsInvalidResponse()
        if time.monotonic() < self._cooldown_until:
            raise SoldCompsRateLimited(max(1, int(self._cooldown_until - time.monotonic())))
        try:
            response = await asyncio.wait_for(self.client.get(
                self.url, params={'q': identity.canonical_query, 'site': market, 'limit': min(self.limit, limit, 20)},
                headers={'Authorization': 'Bearer ' + self.key}), timeout=1.2)
        except (httpx.TimeoutException, asyncio.TimeoutError) as exc:
            raise SoldCompsTimeout() from None
        except httpx.HTTPError as exc:
            raise SoldCompsUnavailable() from None
        if response.status_code == 429:
            retry_after = response.headers.get('Retry-After')
            seconds = None
            if retry_after:
                try:
                    seconds = max(1, min(3600, int(float(retry_after))))
                except ValueError:
                    try:
                        seconds = max(1, min(3600, int((parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds())))
                    except Exception:
                        seconds = None
            seconds = seconds or 60
            self._cooldown_until = time.monotonic() + seconds
            raise SoldCompsRateLimited(seconds)
        if response.status_code >= 500 or response.status_code in (408, 425):
            raise SoldCompsUnavailable()
        if response.status_code >= 400:
            raise SoldCompsUnavailable()
        try:
            data = response.json()
        except Exception:
            raise SoldCompsInvalidResponse() from None
        if not isinstance(data, dict) or not isinstance(data.get('items'), list):
            raise SoldCompsInvalidResponse()
        results = []
        seen = set()
        for item in data['items']:
            if not isinstance(item, dict) or item.get('flags') or item.get('best_offer_price_known') is False:
                continue
            price = item.get('sold_price') or {}
            if not isinstance(price, dict) or price.get('currency') != 'USD' or not item.get('title'):
                continue
            try:
                amount = float(price.get('value'))
                if not math.isfinite(amount) or amount <= 0:
                    continue
            except (TypeError, ValueError, OverflowError):
                continue
            sale_id = str(item.get('sale_id') or item.get('id') or '').strip() or None
            url, sold_at = item.get('url'), item.get('sold_at')
            stable_key = sale_id or (f'{url}|{sold_at}' if url and sold_at else None)
            if stable_key and stable_key in seen:
                continue
            if stable_key:
                seen.add(stable_key)
            results.append(CompSale(title=item['title'], price_cents=round(amount * 100),
                                    url=url, condition=item.get('condition'), sold_at=sold_at,
                                    sale_id=sale_id))
            if len(results) >= 20:
                break
        return SoldCompsBatch(items=results, fetched_at=datetime.now(timezone.utc).isoformat())


class CachedSoldComps:
    def __init__(self,provider:SoldCompsHTTP,cache:TTLCache):
        self.provider,self.cache=provider,cache
        self._locks: dict[str, asyncio.Task] = {}
        self._locks_guard = asyncio.Lock()
    async def search(self,query:str)->list[CompItem]:
        key='sold-comps:'+quote(' '.join(query.casefold().split()),safe='')
        cached=await self.cache.get(key)
        if cached is not None:
            return [CompItem.model_validate(item) for item in cached]
        async with self._locks_guard:
            lock=self._locks.setdefault(key,asyncio.Lock())
        async with lock:
            cached=await self.cache.get(key)
            if cached is not None:
                return [CompItem.model_validate(item) for item in cached]
            results=await self.provider.search(query)
            await self.cache.set(key,[item.model_dump(mode='json') for item in results])
            return results

    async def get_cached(self, identity: SoldIdentity) -> SoldCacheLookup | None:
        key = sold_cache_key(identity)
        cached = await self.cache.get(key)
        if not isinstance(cached, dict) or cached.get('schema_version') != 2:
            return None
        try:
            now = datetime.now(timezone.utc)
            fetched = datetime.fromisoformat(cached['fetched_at'].replace('Z', '+00:00'))
            age = max(0, int((now - fetched).total_seconds()))
            if age >= 14 * 86400 or cached.get('identity_key') != key:
                return None
            batch = SoldCompsBatch(items=cached['items'], provider=cached.get('provider', 'soldcomps.io'),
                                   fetched_at=cached['fetched_at'])
            return SoldCacheLookup(
                items=[CompItem(title=item.title, price=item.price_cents / 100, url=item.url,
                                condition=item.condition, sold_at=item.sold_at, sale_id=item.sale_id)
                       for item in batch.items],
                source='sold_cache', cache_age_seconds=age,
                outcome='cache_hit' if batch.items else 'no_match')
        except Exception:
            return None

    async def lookup(self, identity: SoldIdentity) -> SoldCacheLookup:
        key = sold_cache_key(identity)
        now = datetime.now(timezone.utc)
        cached = await self.get_cached(identity)
        if cached is not None:
            return cached
        task_key = key
        async with self._locks_guard:
            task = self._locks.get(task_key)
            if task is None:
                async def fetch():
                    if hasattr(self.provider, 'search_identity'):
                        batch = await self.provider.search_identity(identity)
                    else:
                        raw = await self.provider.search(identity.canonical_query)
                        batch = SoldCompsBatch(items=[CompSale(
                            title=item.title, price_cents=round(item.price * 100), condition=item.condition,
                            url=item.url, sold_at=item.sold_at, sale_id=getattr(item, 'sale_id', None))
                            for item in raw[:20]], fetched_at=datetime.now(timezone.utc).isoformat())
                    fetched = datetime.fromisoformat(batch.fetched_at.replace('Z', '+00:00'))
                    snapshot = {'schema_version': 2, 'provider': 'soldcomps.io', 'marketplace': 'EBAY_US',
                                'currency': 'USD', 'identity_key': key,
                                'canonical_query': identity.canonical_query,
                                'fetched_at': batch.fetched_at,
                                'fresh_until': (fetched + timedelta(days=7)).isoformat(),
                                'stale_until': (fetched + timedelta(days=14)).isoformat(),
                                'items': [item.model_dump(mode='json') for item in batch.items]}
                    await self.cache.set(key, snapshot, ttl=86400 if not batch.items else 14 * 86400)
                    return batch
                task = asyncio.create_task(fetch())
                self._locks[task_key] = task
        try:
            batch = await task
        finally:
            if task.done():
                async with self._locks_guard:
                    if self._locks.get(task_key) is task:
                        self._locks.pop(task_key, None)
        return SoldCacheLookup(
            items=[CompItem(title=item.title, price=item.price_cents / 100, url=item.url,
                            condition=item.condition, sold_at=item.sold_at, sale_id=item.sale_id)
                   for item in batch.items],
            source='sold_api', cache_age_seconds=0,
            outcome='sold_api_success' if batch.items else 'no_match')

class CachedComps:
    def __init__(self,provider:CompsProvider,cache:TTLCache): self.provider,self.cache=provider,cache
    async def get_comps(self,query:str)->CompsResult:
        key='comps:'+quote(' '.join(query.casefold().split()),safe='')
        cached=await self.cache.get(key)
        if cached:
            result=CompsResult.model_validate(cached);result.cached=True;return result
        result=await self.provider.get_comps(query)
        await self.cache.set(key,result.model_dump(mode='json'))
        return result

class LiveComps:
    def __init__(self,ebay:EbayBrowse,sold:SoldCompsHTTP|None): self.ebay,self.sold=ebay,sold
    async def get_comps(self,query):
        import asyncio
        if self.sold is None:
            active=await self.ebay.active(query)
            return CompsResult(sold=[],active=active,source='ebay_active')
        active,sold=await asyncio.gather(self.ebay.active(query),self.sold.search(query))
        return CompsResult(sold=sold,active=active,source='live')
