import asyncio, base64, io
from decimal import Decimal
import pytest
from PIL import Image
from app.config import Settings
from app.schemas import Category, CompItem, CompsResult, VisionResult, Verdict
from app.services.cache import TTLCache
from app.services.valuation import make_hud, spoken_text, trimmed_median
from app.services.recognition import comparable_listing, normalize_ocr_query, ocr_query_candidates, ocr_title_agreement, search_query_variants, verify_identity, visual_category_listing_matches, visual_category_query, visual_consensus_query, visual_label_category, visual_market_category


class BrowseDouble:
    """Reusable provider fixture with independent rows for each Browse path."""

    def __init__(self, *, gtin=None, keywords=None, image=None):
        self.rows = {'gtin': gtin or [], 'keywords': keywords or [], 'image': image or []}
        self.calls = []

    async def by_gtin(self, gtin):
        self.calls.append(('gtin', gtin))
        return list(self.rows['gtin'])

    async def by_keywords(self, query):
        self.calls.append(('keywords', query))
        return list(self.rows['keywords'])

    async def by_image(self, image):
        self.calls.append(('image', image))
        return list(self.rows['image'])


def consensus_rows(shared_count, total=20):
    rows = []
    for index in range(total):
        if index < shared_count:
            title = f'Ramon Monegal Ibiza Sunset Cafe Eau De Parfum item {index}'
        else:
            title = f'ZXQ{index} KLM{index} product'
        rows.append({'itemId': f'item-{index}', 'title': title})
    return rows

@pytest.mark.parametrize('prices,expected', [([],None),([10],10),([10,20,30],20),([1,2,3,4,5,6,7,8,9,100],5.5)])
def test_trimmed_median(prices,expected): assert trimmed_median(prices)==expected

def test_pending_voice_has_no_verdict_word():
    item=VisionResult(canonical_search_query='Carhartt J97',category=Category.apparel,confidence_score=.9)
    comps=CompsResult(sold=[CompItem(title='jacket',price=p) for p in [130,140,150]],active=[])
    hud=make_hud(item,comps,None,Settings())
    assert hud.verdict==Verdict.pending
    assert spoken_text(hud).startswith('Carhartt J97.')
    assert all(word not in spoken_text(hud) for word in ('Buy.','Marginal.','Pass.'))

@pytest.mark.parametrize('query,title,category', [
    ('plastic shaker bottle', 'Plastic Shaker Bottle 28 oz Gym Protein Mixer', 'home_goods'),
    ('The Spotify Play book', 'The Spotify Play: A Business and Leadership Book', 'media'),
    ('Apple AirPods Pro 2', 'Apple AirPods Pro 2nd Generation Wireless Earbuds', 'electronics'),
    ('Monegal Ibiza Sunset Cafe perfume', 'Ramon Monegal Ibiza Sunset Cafe Eau de Parfum', 'other'),
])
def test_recognition_matches_across_product_categories(query,title,category):
    assert comparable_listing(query,title,category)

def test_recognition_rejects_collectible_shaker_for_ordinary_product():
    assert not comparable_listing(
        'plastic shaker bottle',
        'Rare Vintage Limited Edition Shaker Bottle Promotional Collectible',
        'home_goods',
    )

def test_recognition_rejects_wrong_category_and_replacement_parts():
    assert not comparable_listing('Apple AirPods Pro 2', 'Apple AirPods Pro 2 replacement case only', 'electronics')
    assert not comparable_listing('Apple AirPods Pro 2', 'Apple AirPods Pro 2 case', 'electronics', 'Books & Magazines')

def test_recognition_accepts_ebay_shaker_category_for_generic_bottle():
    assert comparable_listing('shaker bottle', 'Protein Shaker Mixer Blender Cup Bottle', 'home_goods', 'Shake Bottles & Mixers')

@pytest.mark.parametrize('title', [
    'Gamersupps Cups Anime Plastic Shaker Bottles 24oz Reusable Mixer Cups with Lids',
    'Protein Shaker Cup Lot of 6 Multicolor',
    'Blacked Out Faze Shaker Cup (Blacked Out Exclusive) Gfuel',
])
def test_recognition_rejects_special_or_multi_item_bottle_listings(title):
    assert not comparable_listing('shaker bottle',title,'home_goods','Shake Bottles & Mixers')

def test_recognition_accepts_fragrance_marketplace_category():
    assert comparable_listing('ibiza sunset cafe','Ramon Monegal Ibiza Sunset Cafe Eau De Parfum','home_goods','Unisex Fragrances')
    assert comparable_listing('ibiza sunset cafe','Ramon Monegal Ibiza Sunset Cafe Eau De Parfum 100ML','home_goods','Unisex Fragrances')
    assert not comparable_listing('ibiza sunset cafe','Ramon Monegal Ibiza Sunset Cafe EDP 2ml Sample Vial','home_goods','Unisex Fragrances')

def test_search_relaxes_generic_bottle_word_when_needed():
    assert search_query_variants('ibiza sunset cafe bottle')==['ibiza sunset cafe bottle','ibiza sunset cafe']

def test_ocr_fast_path_matches_spaced_product_words_and_rejects_samples():
    assert ocr_title_agreement('#SUNSETCAFE Ibiza','Ramon Monegal Ibiza Sunset Cafe 100 ml Eau De Parfum')
    assert ocr_title_agreement('#SUNSETCAFE Ibiza #SUNSETCAFE Iiza','Ramon Monegal Ibiza Sunset Cafe 100 ml Eau De Parfum')
    assert not ocr_title_agreement('#SUNSETCAFE Ibiza','Ramon Monegal Ibiza Sunset Cafe 2ml Sample Vial')

def test_ocr_query_deduplicates_repeated_and_near_duplicate_reads():
    assert normalize_ocr_query('#SUNSETCAFE Ibiza #SUNSETCAFE Iiza') == 'SUNSETCAFE Ibiza'

def test_visual_consensus_rejects_generic_product_type_only():
    shaker_titles=[f'{"Protein " if n < 7 else ""}Shaker Bottle {n} oz' for n in range(16)]
    shaker_titles += [f'Water Bottle {n} oz' for n in range(4)]
    assert visual_consensus_query(shaker_titles) is None
    fragrance_titles=[f'Ramon Monegal Ibiza Sunset Cafe Eau De Parfum {n}' for n in range(12)]
    assert {'monegal','ibiza'} <= set(visual_consensus_query(fragrance_titles).lower().split())
    assert visual_consensus_query(['Book','Book','Book']) is None


@pytest.mark.parametrize('shared_count,expected', [(13, None), (14, 'cafe ibiza monegal parfum')])
def test_visual_consensus_locks_fourteen_of_twenty_boundary(shared_count, expected):
    result = visual_consensus_query([row['title'] for row in consensus_rows(shared_count)])
    assert result == expected


def test_visual_consensus_requires_ten_titles_and_two_distinctive_terms():
    assert visual_consensus_query([row['title'] for row in consensus_rows(9, total=9)]) is None
    assert visual_consensus_query([row['title'] for row in consensus_rows(0)]) is None
    one_shared_term = [f'Ibiza maker{index} model{index} product' for index in range(20)]
    assert visual_consensus_query(one_shared_term) is None
    generic_only = [f'Perfume fragrance bottle item {index}' for index in range(20)]
    assert visual_consensus_query(generic_only) is None


def test_identity_verification_requires_supported_specific_evidence():
    rows = [{'itemId':'good','title':'Ramon Monegal Ibiza Sunset Cafe Eau De Parfum'}]
    canonical, ids, conflict = verify_identity('query', 'Ibiza Sunset Cafe', rows)
    assert (canonical, ids, conflict) == ('Ibiza Sunset Cafe', ['good'], False)
    assert verify_identity('query', 'headsets', [{'itemId':'broad','title':'Headsets'}]) == (None, [], False)
    assert verify_identity('gtin', '012345678906', [{'itemId':'bad','title':'Radio'}]) == (None, [], False)
    canonical, ids, conflict = verify_identity('gtin', '012345678905', [{'itemId':'ok','title':'Acme Radio'}])
    assert (canonical, ids, conflict) == ('Acme Radio', ['ok'], False)


def test_identity_verification_rejects_variant_conflicts_and_wrong_codes():
    rows = [
        {'itemId':'128','title':'Apple AirPods Pro 2 128GB'},
        {'itemId':'256','title':'Apple AirPods Pro 2 256GB'},
    ]
    assert verify_identity('query', 'Apple AirPods Pro 2', rows) == (None, [], True)
    assert verify_identity('model', 'A2698', [{'itemId':'wrong','title':'Apple AirPods Pro 2 USB-C'}]) == (None, [], False)


def test_ocr_query_candidates_rank_label_blocks_and_keep_code_separate():
    hints = [
        {'text':'Random nearby brand', 'type':'brand', 'confidence':.99, 'region':'foreground','group':0,'line':0},
        {'text':'RAMÓN MONEGAL', 'type':'brand', 'confidence':.91, 'region':'label','group':2,'line':0},
        {'text':'Ibiza Sunset Café', 'type':'raw', 'confidence':.88, 'region':'label','group':2,'line':1},
        {'text':'100 ml Eau de Parfum', 'type':'raw', 'confidence':.95, 'region':'label','group':2,'line':2},
    ]
    assert ocr_query_candidates(hints) == [
        {'kind':'ocr','query':'ramon monegal ibiza sunset cafe'},
    ]
    with_code = hints + [{'text':'A2698', 'type':'model', 'confidence':.9, 'region':'label','group':2,'line':3}]
    assert ocr_query_candidates(with_code)[0] == {'kind':'model','query':'A2698'}
    assert ocr_query_candidates([{'text':'Ibiza Sunset Cafe','confidence':.4,'region':'label'}]) == []
    assert ocr_query_candidates([{'text':'Ibiza Sunset Cafe','confidence':.9,'region':'frame'}]) == []


@pytest.mark.asyncio
async def test_browse_double_keeps_query_paths_and_duplicate_ids_independent():
    duplicate_rows = [
        {'itemId': 'same-id', 'title': 'Ramon Monegal Ibiza Sunset Cafe'},
        {'itemId': 'same-id', 'title': 'Unrelated product listing'},
    ]
    provider = BrowseDouble(gtin=[{'itemId': 'gtin-1'}], keywords=[{'itemId': 'query-1'}], image=duplicate_rows)
    assert await provider.by_gtin('012345678905') == [{'itemId': 'gtin-1'}]
    assert await provider.by_keywords('Ibiza Sunset Cafe') == [{'itemId': 'query-1'}]
    image_rows = await provider.by_image(b'jpeg')
    assert [row['itemId'] for row in image_rows] == ['same-id', 'same-id']
    assert provider.calls == [
        ('gtin', '012345678905'), ('keywords', 'Ibiza Sunset Cafe'), ('image', b'jpeg'),
    ]


@pytest.mark.asyncio
async def test_duplicate_listing_ids_do_not_inflate_visual_consensus():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    repeated=[{'itemId':'same','title':f'Ramon Monegal Ibiza Sunset Cafe Eau De Parfum {index}'} for index in range(14)]
    provider=BrowseDouble(image=repeated)
    image=Image.new('RGB',(16,16),'white');buffer=io.BytesIO();image.save(buffer,format='JPEG')
    app=FastAPI();app.include_router(create_scan_router(provider,NoOpVisionFallback()))
    with TestClient(app) as client:
        response=client.post('/api/v1/scan',json={'image_base64':base64.b64encode(buffer.getvalue()).decode()})
    result=response.json()['result']
    assert result['identity_confirmed'] is False
    assert result['title'] is None
    assert result['comp_count']==0

def test_visual_category_consensus_keeps_broad_identity_explicit():
    titles=[f'Shaker Bottle 24 oz Brand{n}' for n in range(16)]
    assert visual_consensus_query(titles) is None
    assert visual_category_query(titles)=='shaker'

def test_on_device_visual_category_requires_ebay_title_support():
    titles=['Apple MacBook Air laptop '+str(n) for n in range(12)]
    assert visual_label_category(titles,[{'label':'laptop','confidence':0.89}])=='laptop'
    assert visual_label_category(titles,[{'label':'laptop','confidence':0.20}]) is None
    assert visual_label_category(['Blue bottle '+str(n) for n in range(12)],[{'label':'laptop','confidence':0.89}]) is None

def test_market_category_uses_repeated_leaf_categories_and_drops_parts():
    rows=[{'categories':[{'categoryName':'Cell Phones & Smartphones'}]} for _ in range(8)]
    rows += [{'categories':[{'categoryName':'Cell Phone & Smartphone Parts'}]} for _ in range(8)]
    assert visual_market_category(rows)=='smartphone'
    assert visual_category_listing_matches('smartphone','Samsung phone',rows[0]['categories'])
    assert not visual_category_listing_matches('smartphone','OLED replacement screen',rows[8]['categories'])

@pytest.mark.asyncio
async def test_cache_miss_then_hit():
    cache=TTLCache(ttl=30)
    assert await cache.get('x') is None
    await cache.set('x',{'answer':42})
    assert await cache.get('x')=={'answer':42}


@pytest.mark.asyncio
async def test_sold_comps_coalesces_concurrent_cold_queries_and_caches_empty():
    from app.services.comps import CachedSoldComps
    class SoldProvider:
        def __init__(self): self.calls=0
        async def search(self, query):
            self.calls+=1
            await asyncio.sleep(.01)
            return []
    provider=SoldProvider();cached=CachedSoldComps(provider,TTLCache(ttl=30))
    results=await asyncio.gather(cached.search('Acme Radio'),cached.search('  acme   radio '))
    assert results==[[],[]]
    assert provider.calls==1
    assert await cached.search('ACME RADIO')==[]
    assert provider.calls==1

@pytest.mark.asyncio
async def test_scan_endpoint_mocked():
    from httpx import ASGITransport, AsyncClient
    from app.main import app
    from app.main import pile
    await pile.initialize()
    transport=ASGITransport(app=app)
    async with AsyncClient(transport=transport,base_url='http://test') as client:
        result=await client.post('/api/v1/scan/legacy',json={'sku':'Acme Radio','purchase_price':30})
    assert result.status_code==200
    data=result.json()
    assert data['item']['canonical_search_query']=='Acme Radio'
    assert data['hud']['verdict'] in ('STRONG_BUY','MARGINAL','PASS')
    assert data['timings']['t_total']>=0

@pytest.mark.asyncio
async def test_v1_fast_scan_uses_mock_ebay_and_pricing():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.ebay import MockEbayProvider
    from app.services.vision_fallback import NoOpVisionFallback
    application=FastAPI()
    application.include_router(create_scan_router(MockEbayProvider(),NoOpVisionFallback()))
    with TestClient(application) as client:
        response=client.post('/api/v1/scan',json={'barcodes':['012345678905'],'purchase_price':10})
    assert response.status_code==200
    data=response.json()['result']
    assert data['verdict']=='YES'
    assert data['comp_count']==5
    assert data['median']==Decimal('32.00')
    assert len(data['listings'])==5
    assert data['listings'][0]['title'].startswith('GTIN 012345678905 comparable')
    assert data['listings'][0]['price_cents']>0
    assert {option['condition']:option['comp_count'] for option in data['condition_options']}['used']==5

def test_pricing_engine_filters_outlier_and_calculates_roi():
    from decimal import Decimal
    from app.services.pricing_engine import price_summary
    result=price_summary([Decimal(x) for x in ('20','21','22','23','24','5000')],fee_pct=Decimal('.10'),fixed_fee=Decimal('1'),shipping=Decimal('4'),target_roi=Decimal('.5'),purchase_price=Decimal('10'))
    assert result['comp_count']==5
    assert result['median']==Decimal('22.00')
    assert result['max_buy_price']==Decimal('9.87')
    assert result['verdict']=='NO'

def test_pricing_engine_honors_app_minimum_profit_goal():
    from decimal import Decimal
    from app.services.pricing_engine import price_summary
    kwargs=dict(fee_pct=Decimal('.15'),fixed_fee=Decimal('.40'),shipping=Decimal('8'),
                target_roi=Decimal('0'),condition_reserve=Decimal(0),target_profit=Decimal('20'))
    yes=price_summary([Decimal('100')],purchase_price=Decimal('45'),**kwargs)
    no=price_summary([Decimal('100')],purchase_price=Decimal('55'),**kwargs)
    assert yes['max_buy_price']==Decimal('56.60')
    assert yes['estimated_profit']==Decimal('31.60')
    assert yes['verdict']=='YES'
    assert no['estimated_profit']==Decimal('21.60')
    assert no['verdict']=='YES'
    below=price_summary([Decimal('100')],purchase_price=Decimal('57'),**kwargs)
    assert below['verdict']=='NO'

def test_pricing_engine_includes_condition_reserve_and_leaves_missing_price_pending():
    from decimal import Decimal
    from app.services.pricing_engine import price_summary
    kwargs=dict(fee_pct=Decimal('.10'),fixed_fee=Decimal('1'),shipping=Decimal('4'),
                target_roi=Decimal('.5'),purchase_price=None,condition_reserve=Decimal('5'))
    result=price_summary([Decimal('100')],**kwargs)
    assert result['max_buy_price']==Decimal('53.33')
    assert result['verdict'] is None
    assert result['estimated_profit'] is None
    empty=price_summary([],**kwargs)
    assert empty['verdict'] is None

def test_condition_filter_keeps_only_selected_tier():
    from app.services.recognition import condition_matches
    assert condition_matches('Pre-owned - Good','used')
    assert not condition_matches('New with box','used')
    assert condition_matches('New with box','new')
    assert not condition_matches('Open box','new')
    assert condition_matches('Open box','open box')
    assert condition_matches('Very Good - Refurbished','refurbished')
    assert not condition_matches(None,'used')
    assert not condition_matches('Unknown','used')

def test_scan_filters_condition_and_applies_reserve_to_verdict_math():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    class ConditionResults:
        async def by_gtin(self, gtin):
            return [
                {'itemId':'u1','title':'Acme Radio','condition':'Used','price':{'value':'100','currency':'USD'}},
                {'itemId':'u2','title':'Acme Radio','condition':'Pre-owned - Good','price':{'value':'100','currency':'USD'}},
                {'itemId':'n1','title':'Acme Radio','condition':'New with box','price':{'value':'1000','currency':'USD'}},
            ]
        async def by_keywords(self, query): return []
        async def by_image(self, image): return []
    app=FastAPI();app.include_router(create_scan_router(ConditionResults(),NoOpVisionFallback()))
    with TestClient(app) as client:
        response=client.post('/api/v1/scan',json={'barcodes':['012345678905'],'condition':'used',
            'purchase_price':50,'condition_reserve':5,'platform_fee_pct':0,'fixed_fee':0,
            'est_shipping':0,'target_roi_pct':0,'target_profit_usd':20})
    result=response.json()['result']
    assert result['comp_count']==2
    assert result['condition_reserve']==5
    assert result['max_buy_price']==75
    assert result['estimated_profit']==45
    assert result['verdict']=='YES'
    options={option['condition']:option for option in result['condition_options']}
    assert options['used']['comp_count']==2
    assert options['new']['comp_count']==1
    assert options['new']['median']==1000

def test_scan_prefers_condition_matched_sold_comps_and_keeps_active_listings_separate():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.schemas import CompItem
    from app.services.vision_fallback import NoOpVisionFallback
    class ConditionResults:
        async def by_gtin(self, gtin):
            return [
                {'itemId':'a1','title':'Acme Radio','condition':'Used','price':{'value':'120','currency':'USD'}},
                {'itemId':'a2','title':'Acme Radio','condition':'Used','price':{'value':'130','currency':'USD'}},
                {'itemId':'a3','title':'Acme Radio','condition':'New','price':{'value':'180','currency':'USD'}},
            ]
        async def by_keywords(self, query): return []
        async def by_image(self, image): return []
    class Sold:
        async def search(self, query):
            assert query=='Acme Radio'
            return [CompItem(title='Acme Radio tested',price=80,condition='Pre-Owned'),
                    CompItem(title='Acme Radio used',price=100,condition='Used'),
                    CompItem(title='Acme Radio new',price=180,condition='Brand New')]
    app=FastAPI();app.include_router(create_scan_router(ConditionResults(),NoOpVisionFallback(),Sold()))
    with TestClient(app) as client:
        response=client.post('/api/v1/scan',json={'barcodes':['012345678905'],'condition':'used',
            'purchase_price':20,'platform_fee_pct':0,'fixed_fee':0,'est_shipping':0,
            'target_roi_pct':0,'target_profit_usd':20})
    result=response.json()['result']
    assert result['pricing_basis']=='sold'
    assert result['comp_count']==2
    assert result['median']==90
    assert result['verdict']=='YES'
    assert len(result['listings'])==3
    options={option['condition']:option for option in result['condition_options']}
    assert options['used']['pricing_basis']=='sold'
    assert options['used']['comp_count']==2
    assert options['new']['pricing_basis']=='sold'
    assert options['new']['comp_count']==1

@pytest.mark.asyncio
async def test_sold_comps_http_maps_only_usable_us_sale_rows():
    import httpx
    from app.services.comps import SoldCompsHTTP
    seen=[]
    async def handler(request):
        seen.append(request)
        return httpx.Response(200,json={'items':[
            {'title':'Acme Radio used','sold_price':{'value':80,'currency':'USD'},'condition':'Pre-Owned','url':'https://ebay.test/1','flags':[]},
            {'title':'Acme Radio junk','sold_price':{'value':9,'currency':'USD'},'condition':'Used','flags':['accessory']},
            {'title':'Acme Radio GBP','sold_price':{'value':40,'currency':'GBP'},'condition':'Used','flags':[]},
            {'title':'Acme Radio hidden offer','sold_price':{'value':50,'currency':'USD'},'condition':'Used','flags':[],'best_offer_price_known':False},
        ]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        results=await SoldCompsHTTP(client,'https://soldcomps.test/v1/sold','test-key').search('Acme Radio')
    assert len(results)==1
    assert results[0].price==80
    assert results[0].condition=='Pre-Owned'
    assert seen[0].url.params['site']=='EBAY_US'
    assert seen[0].headers['Authorization']=='Bearer test-key'

@pytest.mark.asyncio
async def test_noop_vision_fallback_returns_none():
    from app.services.vision_fallback import NoOpVisionFallback
    assert await NoOpVisionFallback().identify(b'jpeg', ['visible label']) is None

@pytest.mark.asyncio
async def test_unresolved_visual_candidates_are_not_counted_as_comps():
    import base64
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    class UnrelatedVisualResults:
        async def by_gtin(self, gtin): return []
        async def by_keywords(self, query): return []
        async def by_image(self, image):
            return [{'itemId':str(i),'title':f'product{i} model{i} object{i}',
                     'condition':'Used','price':{'value':'20','currency':'USD'}} for i in range(19)]
    image=Image.new('RGB',(16,16),'white');buffer=io.BytesIO();image.save(buffer,format='JPEG')
    application=FastAPI();application.include_router(create_scan_router(UnrelatedVisualResults(),NoOpVisionFallback()))
    with TestClient(application) as client:
        response=client.post('/api/v1/scan',json={'image_base64':base64.b64encode(buffer.getvalue()).decode(),'purchase_price':5})
    result=response.json()['result']
    assert result['title'] is None
    assert result['comp_count']==0
    assert result['low_confidence'] is True

@pytest.mark.asyncio
async def test_unrelated_ocr_search_results_are_not_counted_as_comps():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    class UnrelatedOCRResults:
        async def by_gtin(self, gtin): return []
        async def by_keywords(self, query):
            return [{'itemId':str(i),'title':f'Rare shaker bottle collector edition {i}',
                     'condition':'Used','price':{'value':'3000','currency':'USD'}} for i in range(19)]
        async def by_image(self, image): return []
    application=FastAPI();application.include_router(create_scan_router(UnrelatedOCRResults(),NoOpVisionFallback()))
    with TestClient(application) as client:
        response=client.post('/api/v1/scan',json={'ocr':[{'text':'Monegal Ibiza Sunset Cafe','type':'brand','confidence':0.9}]})
    result=response.json()['result']
    assert result['title'] is None
    assert result['comp_count']==0
    assert result['median'] is None
    assert result['low_confidence'] is True

@pytest.mark.asyncio
async def test_visual_category_comps_are_returned_as_low_confidence_estimate():
    import base64
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    class ShakerVisualResults:
        async def by_gtin(self, gtin): return []
        async def by_keywords(self, query): return []
        async def by_image(self, image):
            return [{'itemId':str(i),'title':f'Shaker Bottle 24 oz Brand{i}',
                     'condition':'Used','price':{'value':str(18+i),'currency':'USD'}} for i in range(16)]
    image=Image.new('RGB',(16,16),'white');buffer=io.BytesIO();image.save(buffer,format='JPEG')
    application=FastAPI();application.include_router(create_scan_router(ShakerVisualResults(),NoOpVisionFallback()))
    with TestClient(application) as client:
        response=client.post('/api/v1/scan',json={'image_base64':base64.b64encode(buffer.getvalue()).decode(),'purchase_price':5})
    result=response.json()['result']
    assert result['title']=='shaker'
    assert result['identity_level']=='category'
    assert result['identity_confirmed'] is False
    assert len(result['listings'])==16
    assert result['comp_count']==0
    assert result['median'] is None
    assert result['verdict'] is None
    assert result['low_confidence'] is True

@pytest.mark.asyncio
async def test_visual_title_consensus_requires_keyword_title_corroboration():
    import base64
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    class VisualConsensusResults:
        async def by_gtin(self, gtin): return []
        async def by_keywords(self, query):
            return [{'itemId':f'keyword{i}','title':f'Apple AirPods wireless earbuds listing {i}',
                     'condition':'Used','price':{'value':str(40+i),'currency':'USD'}} for i in range(5)]
        async def by_image(self, image):
            return [{'itemId':str(i),'title':f'Apple AirPods wireless earbuds listing {i}',
                     'condition':'Used','price':{'value':str(40+i),'currency':'USD'}} for i in range(16)]
    image=Image.new('RGB',(16,16),'white');buffer=io.BytesIO();image.save(buffer,format='JPEG')
    application=FastAPI();application.include_router(create_scan_router(VisualConsensusResults(),NoOpVisionFallback()))
    with TestClient(application) as client:
        response=client.post('/api/v1/scan',json={'image_base64':base64.b64encode(buffer.getvalue()).decode()})
    result=response.json()['result']
    assert result['identity_level']=='query'
    assert result['identity_confirmed'] is True
    assert len(result['listings'])==21
    assert result['comp_count']==21
    assert result['median'] is not None
    assert result['low_confidence'] is False


@pytest.mark.asyncio
async def test_visual_consensus_without_keyword_corroboration_stays_unconfirmed():
    import base64
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    class WeakCorroboration:
        async def by_gtin(self, gtin): return []
        async def by_keywords(self, query):
            return [{'itemId':f'wrong{i}','title':f'Unrelated decorative accessory {i}',
                     'condition':'Used','price':{'value':'99','currency':'USD'}} for i in range(5)]
        async def by_image(self, image):
            return [{'itemId':str(i),'title':f'Apple AirPods wireless earbuds listing {i}',
                     'condition':'Used','price':{'value':'50','currency':'USD'}} for i in range(16)]
    provider=WeakCorroboration()
    image=Image.new('RGB',(16,16),'white');buffer=io.BytesIO();image.save(buffer,format='JPEG')
    app=FastAPI();app.include_router(create_scan_router(provider,NoOpVisionFallback()))
    with TestClient(app) as client:
        response=client.post('/api/v1/scan',json={'image_base64':base64.b64encode(buffer.getvalue()).decode(),'purchase_price':10})
    result=response.json()['result']
    assert result['identity_confirmed'] is False
    assert result['identity_level']=='visual'
    assert len(result['listings'])==16
    assert result['comp_count']==0
    assert result['verdict'] is None

@pytest.mark.asyncio
async def test_inferred_visual_title_automatically_triggers_keyword_comps():
    import base64
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    class VisualThenKeywordResults:
        def __init__(self): self.keyword_query=None
        async def by_gtin(self, gtin): return []
        async def by_keywords(self, query):
            self.keyword_query=query
            return [{'itemId':f'kw{i}','title':f'The Spotify Play hardcover book edition {i}',
                     'condition':'Used','price':{'value':str(20+i),'currency':'USD'}} for i in range(6)]
        async def by_image(self, image):
            return [{'itemId':f'visual{i}','title':f'The Spotify Play book hardcover edition {i}'} for i in range(12)]
    class SoldSpy:
        def __init__(self): self.calls=[]
        async def search(self, query):
            self.calls.append(query)
            return []
    provider=VisualThenKeywordResults()
    sold=SoldSpy()
    app=FastAPI();app.include_router(create_scan_router(provider,NoOpVisionFallback(),sold))
    image=Image.new('RGB',(16,16),'white');buffer=io.BytesIO();image.save(buffer,format='JPEG')
    with TestClient(app) as client:
        response=client.post('/api/v1/scan',json={'image_base64':base64.b64encode(buffer.getvalue()).decode()})
    result=response.json()['result']
    assert provider.keyword_query
    assert result['identity_level']=='query'
    assert result['identity_confirmed'] is True
    assert len(result['listings'])==6
    assert result['comp_count']==6
    assert result['median'] is not None
    assert result['verdict'] is None
    assert result['low_confidence'] is False
    assert sold.calls==[result['title']]

@pytest.mark.asyncio
async def test_text_query_uses_keyword_search_without_a_photo():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    class TypedQueryResults:
        async def by_gtin(self, gtin): return []
        async def by_keywords(self, query):
            assert query == 'Ibiza Sunset Cafe'
            return [{'itemId':str(i),'title':f'Ramon Monegal Ibiza Sunset Cafe bottle {i}',
                     'condition':'Used','price':{'value':str(100+i),'currency':'USD'}} for i in range(5)]
        async def by_image(self, image): return []
    application=FastAPI();application.include_router(create_scan_router(TypedQueryResults(),NoOpVisionFallback()))
    with TestClient(application) as client:
        response=client.post('/api/v1/scan',json={'search_query':'Ibiza Sunset Cafe','purchase_price':5})
    result=response.json()['result']
    assert response.status_code==200
    assert result['identity_level']=='query'
    assert result['comp_count']==5

@pytest.mark.asyncio
async def test_scan_without_any_input_returns_422_not_500():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    application=FastAPI();application.include_router(create_scan_router(None,NoOpVisionFallback()))
    with TestClient(application) as client:
        response=client.post('/api/v1/scan',json={})
    assert response.status_code==422

def test_v2_websocket_streams_gtin_scan(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    monkeypatch.setattr(main,'ebay_search',None)
    app=main.app
    with TestClient(app) as client:
        with client.websocket_connect('/api/v2/scan/ws') as ws:
            ws.send_json({'v':2,'type':'start','scan_id':'0123456789abcdef0123456789abcdef','market':'EBAY_US','currency':'USD','gtin':'012345678905','ocr':[],'condition':'used','purchase_cents':2500,'reserve_cents':0,'allow_cloud_vision':False,'capture_ms':80})
            events=[ws.receive_json() for _ in range(4)]
    assert [event['type'] for event in events]==['hints','matches','valuation','done']
    assert events[1]['decision']=='accept'
    assert events[2]['verdict'] in ('STRONG_BUY','MARGINAL','PASS','UNAVAILABLE')
    assert events[-1]['status']=='complete'


def test_scan_rejects_invalid_retry_and_hint_boundaries_before_provider_calls():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    provider=BrowseDouble()
    app=FastAPI();app.include_router(create_scan_router(provider,NoOpVisionFallback()))
    image=Image.new('RGB',(16,16),'white');buffer=io.BytesIO();image.save(buffer,format='JPEG')
    encoded=base64.b64encode(buffer.getvalue()).decode()
    with TestClient(app) as client:
        assert client.post('/api/v1/scan',json={'retry_image_base64':encoded}).status_code==422
        assert client.post('/api/v1/scan',json={'image_base64':'%%%'}).status_code==422
        assert client.post('/api/v1/scan',json={'image_base64':encoded,'retry_image_base64':'%%%'}).status_code==422
        assert client.post('/api/v1/scan',json={'image_base64':encoded,'ocr':[{'text':'x'*181,'confidence':.9}]}).status_code==422
        assert client.post('/api/v1/scan',json={'image_base64':encoded,'ocr':[{'text':f'item{i}','confidence':.9} for i in range(21)]}).status_code==422
        large=Image.new('RGB',(641,1),'white');large_buffer=io.BytesIO();large.save(large_buffer,format='JPEG')
        assert client.post('/api/v1/scan',json={'image_base64':base64.b64encode(large_buffer.getvalue()).decode()}).status_code==422
        assert client.post('/api/v1/scan',json={'image_base64':base64.b64encode(b'x'*160001).decode()}).status_code==422
    assert provider.calls==[]


def test_scan_accepts_multipart_primary_and_retry_images():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scan import create_scan_router
    from app.services.vision_fallback import NoOpVisionFallback
    provider=BrowseDouble()
    app=FastAPI();app.include_router(create_scan_router(provider,NoOpVisionFallback()))
    image=Image.new('RGB',(16,16),'white');buffer=io.BytesIO();image.save(buffer,format='JPEG')
    with TestClient(app) as client:
        response=client.post('/api/v1/scan',files={'image':('primary.jpg',buffer.getvalue(),'image/jpeg'),
            'retry_image':('retry.jpg',buffer.getvalue(),'image/jpeg')},
            data={'ocr':'[{"text":"Ibiza Sunset Cafe","confidence":0.9,"region":"label","group":1,"line":0}]'})
    assert response.status_code==200
