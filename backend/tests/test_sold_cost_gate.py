import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.schemas.scan import SoldIdentity
from app.services.cache import TTLCache
from app.services.comps import (CachedSoldComps, SoldCompsHTTP, SoldCompsRateLimited,
                                sold_cache_key)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.scan import create_scan_router
from app.services.vision_fallback import NoOpVisionFallback


def test_sold_cache_key_uses_validated_gtin_and_normalized_name_hash():
    assert sold_cache_key(SoldIdentity(canonical_query='Acme Radio', gtin='012345678905')).endswith('00012345678905')
    assert ':gtin:' not in sold_cache_key(SoldIdentity(canonical_query='Acme Radio', gtin='012345678904'))
    left = SoldIdentity(canonical_query='ignored', brand='ACME', model='RáDio-2', key_variant='100 ML')
    right = SoldIdentity(canonical_query='ignored other', brand='acme', model='radio 2', key_variant='100 ml')
    assert sold_cache_key(left) == sold_cache_key(right)
    assert sold_cache_key(left) != sold_cache_key(SoldIdentity(brand='ACME', model='Radio 2', key_variant='50 ml', canonical_query='x'))


def test_scan_valuation_contract_defaults_and_rejects_unknown_sources():
    from pydantic import ValidationError
    from app.schemas.scan import ScanDecision
    result = ScanDecision(title=None, verdict=None, confidence=0, low_confidence=False)
    assert result.valuation_source == 'none'
    assert result.sold_lookup_outcome == 'not_attempted'
    with pytest.raises(ValidationError):
        ScanDecision(title='Acme Radio', verdict=None, confidence=.9, low_confidence=False,
                     valuation_source='paid-provider-secret')


@pytest.mark.asyncio
async def test_v2_cache_coalesces_concurrent_fetches_and_serves_stale_without_refresh():
    # Keep the provider self-contained and observable; it returns one successful sale batch.
    from app.schemas.scan import SoldCompsBatch, CompSale
    class SaleProvider:
        def __init__(self): self.calls = 0
        async def search_identity(self, identity):
            self.calls += 1
            await asyncio.sleep(.01)
            return SoldCompsBatch(items=[CompSale(title=identity.canonical_query, price_cents=10000,
                                                  condition='Used', sale_id='sale-1')],
                                  fetched_at=datetime.now(timezone.utc).isoformat())

    provider = SaleProvider()
    cached = CachedSoldComps(provider, TTLCache(ttl=1))
    identity = SoldIdentity(canonical_query='Acme Radio')
    first, second = await asyncio.gather(cached.lookup(identity), cached.lookup(identity))
    assert provider.calls == 1
    assert first.items[0].price == second.items[0].price == 100
    key = sold_cache_key(identity)
    snapshot = await cached.cache.get(key)
    snapshot['fetched_at'] = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    await cached.cache.set(key, snapshot, ttl=86400)
    stale = await cached.lookup(identity)
    assert stale.source == 'sold_cache'
    assert stale.cache_age_seconds >= 8 * 86400
    assert provider.calls == 1
    snapshot['fetched_at'] = (datetime.now(timezone.utc) - timedelta(days=15)).isoformat()
    await cached.cache.set(key, snapshot, ttl=86400)
    expired = await cached.lookup(identity)
    assert expired.source == 'sold_api'
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_sold_http_distinguishes_empty_from_malformed_and_preserves_distinct_sales():
    async def handler(request):
        return httpx.Response(200, json={'items': [
            {'id': 'one', 'title': 'Acme Radio', 'sold_price': {'value': '100', 'currency': 'USD'}, 'condition': 'Used'},
            {'id': 'two', 'title': 'Acme Radio', 'sold_price': {'value': '100', 'currency': 'USD'}, 'condition': 'Used'},
            {'id': 'one', 'title': 'duplicate', 'sold_price': {'value': '90', 'currency': 'USD'}, 'condition': 'Used'},
        ]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        rows = await SoldCompsHTTP(client, 'https://sold.test', 'secret').search('Acme Radio')
    assert len(rows) == 2
    assert rows[0].price == rows[1].price == 100

    async def malformed(request): return httpx.Response(200, json={'unexpected': []})
    async with httpx.AsyncClient(transport=httpx.MockTransport(malformed)) as client:
        with pytest.raises(Exception) as raised:
            await SoldCompsHTTP(client, 'https://sold.test', 'secret').search('Acme Radio')
    assert raised.type.__name__ == 'SoldCompsInvalidResponse'


@pytest.mark.asyncio
async def test_sold_http_honors_retry_after_cooldown_without_second_attempt():
    calls = []
    async def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={'Retry-After': '12'})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = SoldCompsHTTP(client, 'https://sold.test', 'never-in-output')
        with pytest.raises(SoldCompsRateLimited) as first:
            await provider.search('Acme Radio')
        with pytest.raises(SoldCompsRateLimited) as second:
            await provider.search('Acme Radio')
    assert first.value.retry_after_seconds == 12
    assert second.value.retry_after_seconds >= 1
    assert len(calls) == 1


def test_scan_gate_skip_makes_zero_paid_calls_and_keeps_missing_buy_pending():
    class Browse:
        async def by_gtin(self, gtin):
            return [{'itemId': f'item-{i}', 'title': 'Acme Radio', 'condition': 'Used',
                     'price': {'value': '100', 'currency': 'USD'},
                     'shippingOptions': [{'shippingCost': {'value': '0', 'currency': 'USD'}}],
                     'seller': {'username': f'seller-{i % 3}'}} for i in range(5)]
        async def by_keywords(self, query): return []
        async def by_image(self, image): return []
    class Sold:
        def __init__(self): self.calls = 0
        async def search(self, query): self.calls += 1; return []
    sold = Sold()
    app = FastAPI()
    app.include_router(create_scan_router(Browse(), NoOpVisionFallback(), sold, active_gate_enabled=True))
    with TestClient(app) as client:
        response = client.post('/api/v1/scan', json={'barcodes': ['012345678905'], 'purchase_price': 500,
            'target_roi_pct': 0, 'target_profit_usd': 20})
        pending = client.post('/api/v1/scan', json={'barcodes': ['012345678905'], 'purchase_price': None,
            'target_roi_pct': 0, 'target_profit_usd': 200})
    result = response.json()['result']
    assert response.status_code == 200
    assert result['valuation_source'] == 'active_gate_skip'
    assert result['active_gate']['status'] == 'skip_low_margin'
    assert result['verdict'] == 'NO'
    assert result['condition_options'][0]['valuation_source'] == 'active_gate_skip'
    assert result['low_confidence'] is True
    assert pending.json()['result']['verdict'] is None
    assert sold.calls == 0


def test_profitable_active_gate_miss_calls_provider_once_and_keeps_sources_separate():
    class Browse:
        async def by_gtin(self, gtin):
            return [{'itemId': f'item-{i}', 'title': 'Acme Radio', 'condition': 'Used',
                     'price': {'value': '200', 'currency': 'USD'},
                     'shippingOptions': [{'shippingCost': {'value': '0', 'currency': 'USD'}}],
                     'seller': {'username': f'seller-{i % 3}'}} for i in range(5)]
        async def by_keywords(self, query): return []
        async def by_image(self, image): return []
    class Sold:
        def __init__(self): self.calls = []
        async def search(self, query):
            self.calls.append(query)
            from app.schemas import CompItem
            return [CompItem(title='Acme Radio sold', price=150, condition='Used', sale_id='s1')]
    sold = Sold()
    app = FastAPI()
    app.include_router(create_scan_router(Browse(), NoOpVisionFallback(), sold, active_gate_enabled=True))
    with TestClient(app) as client:
        response = client.post('/api/v1/scan', json={'barcodes': ['012345678905'], 'purchase_price': 50,
            'target_roi_pct': 0, 'target_profit_usd': 20})
    result = response.json()['result']
    assert result['active_gate']['status'] == 'eligible'
    assert result['valuation_source'] == 'sold_api'
    assert result['pricing_basis'] == 'sold'
    assert result['condition_options'][0]['valuation_source'] == 'sold_api'
    assert sold.calls == ['Acme Radio']


def test_provider_failure_returns_low_confidence_active_fallback_without_key_details(caplog):
    class Browse:
        async def by_gtin(self, gtin):
            return [{'itemId': f'item-{i}', 'title': 'Acme Radio', 'condition': 'Used',
                     'price': {'value': '200', 'currency': 'USD'},
                     'shippingOptions': [{'shippingCost': {'value': '0', 'currency': 'USD'}}],
                     'seller': {'username': f'seller-{i % 3}'}} for i in range(5)]
        async def by_keywords(self, query): return []
        async def by_image(self, image): return []
    class Sold:
        async def search(self, query): raise RuntimeError('private-provider-token')
    app = FastAPI()
    app.include_router(create_scan_router(Browse(), NoOpVisionFallback(), Sold(), active_gate_enabled=True))
    with TestClient(app) as client:
        response = client.post('/api/v1/scan', json={'barcodes': ['012345678905'], 'purchase_price': 50})
    result = response.json()['result']
    assert result['valuation_source'] == 'active_fallback'
    assert result['sold_lookup_outcome'] == 'unavailable'
    assert result['low_confidence'] is True
    assert 'private-provider-token' not in response.text
    assert 'private-provider-token' not in caplog.text


@pytest.mark.asyncio
async def test_fresh_sold_cache_precedes_active_gate_skip():
    class Browse:
        async def by_gtin(self, gtin):
            return [{'itemId': f'item-{i}', 'title': 'Acme Radio', 'condition': 'Used',
                     'price': {'value': '100', 'currency': 'USD'},
                     'shippingOptions': [{'shippingCost': {'value': '0', 'currency': 'USD'}}],
                     'seller': {'username': f'seller-{i % 3}'}} for i in range(5)]
        async def by_keywords(self, query): return []
        async def by_image(self, image): return []
    from app.schemas.scan import SoldCompsBatch, CompSale
    class Provider:
        def __init__(self): self.calls = 0
        async def search_identity(self, identity):
            self.calls += 1
            return SoldCompsBatch(items=[CompSale(title='Acme Radio Used', price_cents=10000,
                condition='Used', sale_id='sale')], fetched_at=datetime.now(timezone.utc).isoformat())
    provider = Provider()
    cached = CachedSoldComps(provider, TTLCache())
    await cached.lookup(SoldIdentity(canonical_query='Acme Radio', gtin='012345678905'))
    app = FastAPI()
    app.include_router(create_scan_router(Browse(), NoOpVisionFallback(), cached, active_gate_enabled=True))
    with TestClient(app) as client:
        response = client.post('/api/v1/scan', json={'barcodes': ['012345678905'], 'purchase_price': 500,
            'target_roi_pct': 0, 'target_profit_usd': 20})
    result = response.json()['result']
    assert result['valuation_source'] == 'sold_cache'
    assert result['active_gate']['status'] == 'skip_low_margin'
    assert provider.calls == 1


@pytest.mark.asyncio
async def test_cached_unrelated_sale_is_filtered_before_it_can_be_priced():
    from app.schemas.scan import CompSale, SoldCompsBatch

    class Browse:
        async def by_gtin(self, gtin):
            return [{'itemId': f'item-{i}', 'title': 'Acme Radio', 'condition': 'Used',
                     'price': {'value': '100', 'currency': 'USD'}} for i in range(5)]
        async def by_keywords(self, query): return []
        async def by_image(self, image): return []

    class Provider:
        async def search_identity(self, identity):
            return SoldCompsBatch(items=[CompSale(title='Chanel perfume', price_cents=90000,
                condition='Used', sale_id='unrelated-case')],
                fetched_at=datetime.now(timezone.utc).isoformat())

    identity = SoldIdentity(canonical_query='Acme Radio', gtin='012345678905')
    cached = CachedSoldComps(Provider(), TTLCache())
    await cached.lookup(identity)
    app = FastAPI()
    app.include_router(create_scan_router(Browse(), NoOpVisionFallback(), cached))
    with TestClient(app) as client:
        response = client.post('/api/v1/scan', json={'barcodes': [identity.gtin], 'purchase_price': 20,
            'target_roi_pct': 0, 'target_profit_usd': 0})

    result = response.json()['result']
    assert response.status_code == 200
    assert result['sold_listings'] == []
    assert result['pricing_basis'] == 'active_asking'
    assert result['valuation_source'] == 'active_fallback'


def test_fastapi_beta_key_protects_native_scan_and_hides_legacy_api_but_not_health():
    from app import main
    from fastapi.websockets import WebSocketDisconnect
    app = main.app
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(main.cfg, 'api_auth_required', True)
        patch.setattr(main.cfg, 'api_access_key', 'beta-test-key')
        with TestClient(app) as client:
            health = client.get('/health')
            denied = client.get('/api/v1/buy-pile')
            allowed = client.get('/api/v1/buy-pile', headers={'X-Rezilla-Access-Key': 'beta-test-key'})
            no_key_scan = client.post('/api/v1/scan', json={})
            wrong_key_scan = client.post('/api/v1/scan', json={}, headers={'X-Rezilla-Access-Key': 'wrong-key'})
            legacy = client.post('/api/v1/scan/legacy', json={}, headers={'X-Rezilla-Access-Key': 'beta-test-key'})
            multipart_legacy = client.post('/api/v1/scan/legacy/multipart', headers={'X-Rezilla-Access-Key': 'beta-test-key'})
            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect('/api/v1/scan/ws', headers={'X-Rezilla-Access-Key': 'beta-test-key'}):
                    pass
            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect('/api/v2/scan/ws', headers={'X-Rezilla-Access-Key': 'beta-test-key'}):
                    pass
    assert health.status_code == 200
    assert denied.status_code == 404
    assert allowed.status_code == 404
    assert legacy.status_code == 404
    assert multipart_legacy.status_code == 404
    assert no_key_scan.status_code == 401
    assert wrong_key_scan.status_code == 401


@pytest.mark.asyncio
async def test_beta_key_rejects_non_ascii_without_raising():
    from app import main
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(main.cfg, 'api_auth_required', True)
        patch.setattr(main.cfg, 'api_access_key', 'beta-test-key')
        assert await main._check_api_access('clé', count_scan=False) == (401, 'This beta API requires an access key.')


def test_ready_fails_closed_when_auth_or_ebay_is_missing():
    from app import main
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(main.cfg, 'api_auth_required', True)
        patch.setattr(main.cfg, 'api_access_key', '')
        patch.setattr(main, 'ebay_search', object())
        with TestClient(main.app) as client:
            missing_key = client.get('/ready')
            patch.setattr(main.cfg, 'api_access_key', 'beta-test-key')
            patch.setattr(main, 'ebay_search', None)
            missing_ebay = client.get('/ready')
    assert missing_key.status_code == 503
    assert missing_key.json()['detail'] == 'API access key is not configured.'
    assert missing_ebay.status_code == 503
    assert missing_ebay.json()['detail'] == 'Live eBay Browse credentials are not configured.'


@pytest.mark.asyncio
async def test_legacy_live_comps_never_calls_sold_provider_when_disabled():
    from app.services.comps import LiveComps

    class ActiveOnlyEbay:
        async def active(self, query):
            return []

    result = await LiveComps(ActiveOnlyEbay(), None).get_comps('confirmed item')
    assert result.active == []
    assert result.sold == []
    assert result.source == 'ebay_active'


@pytest.mark.asyncio
async def test_beta_scan_budget_is_atomic_and_fails_closed_at_limit():
    from app import main
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(main.cfg, 'api_auth_required', True)
        patch.setattr(main.cfg, 'api_access_key', 'beta-test-key')
        patch.setattr(main.cfg, 'api_scans_per_minute', 1)
        patch.setattr(main.cfg, 'api_scans_per_day', 1)
        main._minute_scans.clear()
        main._daily_scans = 0
        main._usage_day = datetime.now(timezone.utc).date()
        outcomes = await asyncio.gather(*(
            main._check_api_access('beta-test-key', count_scan=True) for _ in range(12)
        ))
    assert outcomes.count(None) == 1
    assert outcomes.count((429, 'Beta scan limit reached. Try again later.')) == 11
