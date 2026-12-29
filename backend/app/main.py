import asyncio, base64, hashlib, io, logging, time, re, secrets
from contextlib import asynccontextmanager
from collections import deque
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from PIL import Image, UnidentifiedImageError
import httpx
from app.config import get_settings
from app.schemas import ScanRequest, ScanResponse, Timings, HUDCard
from app.services.audio import MockTTS, HTTPStreamTTS
from app.services.buy_pile import BuyPile
from app.services.cache import TTLCache
from app.services.comps import MockComps, CachedComps, CachedSoldComps, EbayBrowse, SoldCompsHTTP, LiveComps
from app.services.valuation import make_hud, spoken_text
from app.services.vision import MockVision, OpenAICompatibleVision, normalize_identifier
from app.services.recognition import comparable_listing, ocr_title_agreement, search_query_variants, visual_consensus_query
from app.api.scan import create_scan_router
from app.services.ebay import BrowseEbayProvider
from app.services.vision_fallback import NoOpVisionFallback

log=logging.getLogger('copilot.latency')
cfg=get_settings()
http=httpx.AsyncClient(timeout=httpx.Timeout(1.4,connect=.35),limits=httpx.Limits(max_connections=40,max_keepalive_connections=20))
sold_http=httpx.AsyncClient(timeout=httpx.Timeout(.9,connect=.3),limits=httpx.Limits(max_connections=20,max_keepalive_connections=10))
cache=TTLCache(cfg.cache_ttl_seconds,cfg.redis_url)
vision=MockVision()
vision_fallback=NoOpVisionFallback()
if cfg.comps_provider=='live' and cfg.ebay_client_id and cfg.ebay_client_secret:
    # Legacy endpoints may use active listings, but paid sold comps are only
    # reachable when the explicit feature flag and key are both configured.
    legacy_sold=(SoldCompsHTTP(http,cfg.sold_comps_url,cfg.sold_comps_api_key)
                 if cfg.sold_comps_enabled and cfg.sold_comps_url and cfg.sold_comps_api_key else None)
    provider=LiveComps(EbayBrowse(http,cfg.ebay_client_id,cfg.ebay_client_secret),legacy_sold)
else: provider=MockComps()
comps=CachedComps(provider,cache)
ebay_search=EbayBrowse(http,cfg.ebay_client_id,cfg.ebay_client_secret) if cfg.ebay_client_id and cfg.ebay_client_secret else None
tts=HTTPStreamTTS(http,cfg.tts_base_url,cfg.tts_api_key) if cfg.tts_provider=='http' else MockTTS()
pile=BuyPile(cfg.sqlite_path)
sold_provider=(CachedSoldComps(SoldCompsHTTP(sold_http,cfg.sold_comps_url,cfg.sold_comps_api_key),cache)
               if cfg.sold_comps_enabled and cfg.sold_comps_api_key else None)

@asynccontextmanager
async def lifespan(app):
    await pile.initialize()
    yield
    await http.aclose()
    await sold_http.aclose()

app=FastAPI(title='Rezilla Wearable Copilot',version='0.1.0',lifespan=lifespan)
fast_ebay=BrowseEbayProvider(ebay_search) if ebay_search is not None else None
app.include_router(create_scan_router(fast_ebay,NoOpVisionFallback(),sold_provider,
                                      active_gate_enabled=cfg.active_gate_enabled,
                                      active_to_sold_factor=cfg.active_to_sold_factor))

_usage_lock=asyncio.Lock()
_minute_scans=deque()
_daily_scans=0
_usage_day=datetime.now(timezone.utc).date()
_SCAN_PATHS={'/api/v1/scan','/api/v1/scan/legacy','/api/v1/scan/legacy/multipart'}

async def _check_api_access(presented: str | None, *, count_scan: bool):
    global _daily_scans, _usage_day
    if cfg.api_auth_required:
        if not cfg.api_access_key:
            return 503, 'API access key is not configured.'
        if not presented or not presented.isascii() or not secrets.compare_digest(presented, cfg.api_access_key):
            return 401, 'This beta API requires an access key.'
    if not count_scan:
        return None
    now=time.monotonic()
    today=datetime.now(timezone.utc).date()
    async with _usage_lock:
        if today != _usage_day:
            _usage_day=today
            _daily_scans=0
            _minute_scans.clear()
        while _minute_scans and now-_minute_scans[0] >= 60:
            _minute_scans.popleft()
        if len(_minute_scans) >= cfg.api_scans_per_minute or _daily_scans >= cfg.api_scans_per_day:
            return 429, 'Beta scan limit reached. Try again later.'
        _minute_scans.append(now)
        _daily_scans+=1
    return None

@app.middleware('http')
async def protect_api(request: Request, call_next):
    path=request.url.path
    if path.startswith('/api/'):
        # Hosted beta exposes the authenticated native HTTP scan only. Legacy
        # routes and the global buy pile are not part of this beta contract.
        if cfg.api_auth_required and path != '/api/v1/scan':
            return JSONResponse(status_code=404,content={'detail':'Not found.'})
        error=await _check_api_access(request.headers.get('x-rezilla-access-key'),
                                      count_scan=request.method == 'POST' and path in _SCAN_PATHS)
        if error:
            return JSONResponse(status_code=error[0],content={'detail':error[1]})
    return await call_next(request)

def parse_image(data:str|None)->bytes|None:
    if not data:return None
    try:
        raw=base64.b64decode(data,validate=True)
        with Image.open(io.BytesIO(raw)) as image:
            if image.format!='JPEG' or max(image.size)>1024: raise ValueError()
        if len(raw)>512_000: raise ValueError()
        return raw
    except (ValueError,UnidentifiedImageError): raise HTTPException(422,'Image must be JPEG, <=1024px and <=512KB.')

@app.post('/api/v1/scan/legacy',response_model=ScanResponse)
async def scan(body:ScanRequest,request:Request):
    start=time.perf_counter()
    image=parse_image(body.image_base64)
    t_capture=body.t_capture_ms or 0;t_upload=body.t_upload_ms or 0
    vision_start=time.perf_counter()
    identifier=body.barcode or body.sku
    item=normalize_identifier(identifier,body.ocr_hints) if identifier else await vision.identify(image,body.ocr_hints,body.voice_note)
    t_vision=(time.perf_counter()-vision_start)*1000
    if item.confidence_score<.5: raise HTTPException(422,'Item identification is uncertain. Retake the photo or provide a barcode/SKU.')
    comps_start=time.perf_counter()
    result=await comps.get_comps(item.canonical_search_query)
    t_comps=(time.perf_counter()-comps_start)*1000
    card=make_hud(item,result,body.purchase_price,cfg)
    audio_start=time.perf_counter();speech=spoken_text(card)
    audio=await tts.synthesize(speech);t_tts=(time.perf_counter()-audio_start)*1000
    card.save_id=await pile.save({'item':item.model_dump(),'comps':result.model_dump(),'hud':card.model_dump()})
    timings=Timings(t_capture=t_capture,t_upload=t_upload,t_vision=t_vision,t_comps=t_comps,t_tts=t_tts,t_total=(time.perf_counter()-start)*1000)
    log.info('scan timings %s',timings.model_dump_json())
    return ScanResponse(item=item,sold_count=len(result.sold),active_count=len(result.active),hud=card,spoken_text=speech,
                        audio_base64=base64.b64encode(audio).decode() if audio else None,timings=timings)

@app.post('/api/v1/scan/legacy/multipart',response_model=ScanResponse)
async def scan_multipart(request:Request):
    form=await request.form();raw=await form['image'].read()
    values={k:v for k,v in form.items() if k!='image'}
    body=ScanRequest(image_base64=base64.b64encode(raw).decode(),**values)
    return await scan(body,request)

@app.websocket('/api/v1/scan/ws')
async def scan_ws(ws:WebSocket):
    if cfg.api_auth_required:
        await ws.close(code=4404,reason='Not found.');return
    error=await _check_api_access(ws.headers.get('x-rezilla-access-key'),count_scan=True)
    if error:
        await ws.close(code=4401 if error[0] == 401 else 4429,reason=error[1]);return
    await ws.accept()
    try:
        body=ScanRequest.model_validate(await ws.receive_json())
        result=await scan(body,ws) # Same timed pipeline, send result as a single first MVP event.
        await ws.send_json({'type':'verdict','data':result.model_dump(mode='json')})
    except WebSocketDisconnect: return
    except Exception as exc: await ws.send_json({'type':'error','detail':str(exc)[:240]})
    finally: await ws.close()

@app.websocket('/api/v2/scan/ws')
async def scan_ws_v2(ws:WebSocket):
    """Small event-driven scan endpoint. v1 remains available for existing clients."""
    if cfg.api_auth_required:
        await ws.close(code=4404,reason='Not found.');return
    error=await _check_api_access(ws.headers.get('x-rezilla-access-key'),count_scan=True)
    if error:
        await ws.close(code=4401 if error[0] == 401 else 4429,reason=error[1]);return
    await ws.accept();start=time.perf_counter();seq=0;scan_id='';stage='start'
    async def emit(kind, **fields):
        nonlocal seq
        seq+=1
        await ws.send_json({'v':2,'scan_id':scan_id,'type':kind,'seq':seq,'elapsed_ms':round((time.perf_counter()-start)*1000),**fields})
    try:
        first=await asyncio.wait_for(ws.receive_json(),timeout=5)
        if first.get('v')!=2 or first.get('type')!='start' or not re.fullmatch(r'[0-9a-f]{32}',first.get('scan_id','')): raise ValueError('Invalid start frame')
        scan_id=first['scan_id'];gtin=first.get('gtin');hints=[str(x.get('text','')) for x in first.get('ocr',[]) if isinstance(x,dict) and float(x.get('confidence',0))>=.55]
        await emit('hints',gtin=gtin,ocr=[{'text':x.get('text',''),'confidence':x.get('confidence',0)} for x in first.get('ocr',[]) if isinstance(x,dict)],route='gtin' if gtin else 'image')
        image=None
        route='gtin' if gtin else 'image'
        if route=='image':
            await emit('need_image',reason='no_identifier')
            frame=await asyncio.wait_for(ws.receive_json(),timeout=5)
            if frame.get('type')=='cancel': return await emit('done',status='cancelled')
            if frame.get('type')!='image': raise ValueError('Expected image frame')
            image=parse_image(frame.get('jpeg_base64'))
            if not image: raise ValueError('Invalid image')
            if frame.get('sha256') and hashlib.sha256(image).hexdigest()!=frame['sha256']: raise ValueError('Image digest mismatch')
        identity=None;rows=[]
        stage='ebay_lookup'
        if ebay_search:
            raw=await (ebay_search.by_gtin(gtin) if route=='gtin' else ebay_search.by_image(image))
            rows=raw
        else:
            rows=[{'title':' '.join(hints) or 'Item from photo','price':{'value':'125','currency':'USD'},'itemId':'fixture','condition':'Used'}]
        # A barcode miss falls back to the actual photo and text instead of ending
        # the scan before vision has a chance to identify the product.
        if route=='gtin' and not rows and image is None:
            await emit('need_image',reason='gtin_no_matches')
            frame=await asyncio.wait_for(ws.receive_json(),timeout=5)
            if frame.get('type')!='image':raise ValueError('Expected image frame after GTIN miss')
            image=parse_image(frame.get('jpeg_base64'))
            if not image:raise ValueError('Invalid image')
            if frame.get('sha256') and hashlib.sha256(image).hexdigest()!=frame['sha256']:raise ValueError('Image digest mismatch')
            route='image'
            rows=await ebay_search.by_image(image) if ebay_search else rows
        title=rows[0].get('title','') if rows else ''
        comps_query=title
        vision_score=0.0
        # OCR + eBay image agreement is the sub-second path. Require two
        # independently returned titles to contain two readable label
        # terms; otherwise leave the decision to the vision fallback.
        if image and hints and rows:
            ocr_matches=[row for row in rows if any(ocr_title_agreement(hint,row.get('title','')) for hint in hints)]
            if len(ocr_matches)>=2:
                rows=ocr_matches
                title=rows[0].get('title','')
                comps_query=title
                route='ocr_visual'
                vision_score=.92
        if route!='ocr_visual' and image and rows:
            visual_query=visual_consensus_query([row.get('title','') for row in rows])
            if visual_query:
                consensus_rows=[row for row in rows if comparable_listing(visual_query,row.get('title',''),'other')]
                if len(consensus_rows)>=5:
                    rows=consensus_rows
                    title=visual_query
                    comps_query=visual_query
                    route='visual_consensus'
                    vision_score=.82
        stage='vision_fallback'
        fallback_invoked=False
        if len(rows)<3 or vision_score<.65:
            fallback_invoked=True
            await vision_fallback.identify(image or b'',hints)
        if not title:
            return await emit('matches',via=route,candidates=[],decision='retake',reason='No reliable comparable listings found')
        score=1.0 if route=='gtin' else .92 if route=='ocr_visual' and len(rows)>=2 else .86 if route=='visual_consensus' and len(rows)>=5 else .90 if route=='vision' and vision_score>=.50 and len(rows)>=3 else .90 if route=='keywords' and len(rows)>=3 else .55
        candidate={'name':title[:120],'brand':None,'model':None,'variant':None,'category':None,'score':score,'support':min(len(rows),50)}
        listings=[{'id':str(row.get('itemId') or index),'title':row.get('title',''),'condition':row.get('condition','Unknown'),'price_cents':round(float(row.get('price',{}).get('value',0))*100),'url':row.get('itemWebUrl'),'image':(row.get('image') or {}).get('imageUrl')} for index,row in enumerate(rows) if row.get('price',{}).get('currency')=='USD']
        decision='accept' if score>=.85 else 'retake'
        await emit('matches',via=route,candidates=[candidate],listings=listings,decision=decision,reason='Verified identifier and comparable listings' if score>=.85 else 'No reliable comparable listings found for this item')
        if decision=='retake':
            return await emit('valuation',item=candidate,condition=first.get('condition','unknown'),basis='none',sample_size=0,range_cents=None,net_cents=None,max_buy_cents=None,verdict='PASS',reason='No reliable comps; pass to avoid a misleading profit estimate')
        stage='valuation'
        result=await comps.get_comps(comps_query or title)
        item=normalize_identifier(title,hints)
        card=make_hud(item,result,first.get('purchase_cents')/100 if first.get('purchase_cents') is not None else None,cfg)
        await emit('valuation',item=candidate,condition=first.get('condition','unknown'),basis='sold' if result.sold else 'active' if result.active else 'none',sample_size=len(result.sold or result.active),range_cents=None if not result.sold else {'low':round(min(x.price for x in result.sold)*100),'median':round((card.median_sold or 0)*100),'high':round(max(x.price for x in result.sold)*100)},net_cents=None if card.net_profit is None else round(card.net_profit*100),max_buy_cents=None if card.max_buy_price is None else round(card.max_buy_price*100),verdict=card.verdict.value,reason='See sample count and condition before buying',fallback_invoked=fallback_invoked,low_confidence=fallback_invoked)
        await emit('done',status='complete')
    except WebSocketDisconnect:return
    except asyncio.TimeoutError:
        try: await emit('error',code='timeout',retryable=True)
        except Exception: pass
    except Exception as exc:
        log.exception('v2 scan failed stage=%s scan_id=%s',stage,scan_id)
        try: await emit('error',code='invalid_input' if isinstance(exc,(ValueError,KeyError)) else 'provider_unavailable',retryable=not isinstance(exc,(ValueError,KeyError)))
        except Exception: pass
    finally:
        try: await ws.close()
        except Exception: pass

@app.post('/api/v1/buy-pile')
async def save_buy_pile(payload:dict): return {'save_id':await pile.save(payload)}

@app.get('/api/v1/buy-pile')
async def get_buy_pile(): return await pile.list()

@app.get('/health')
async def health(): return {'ok':True,'vision':cfg.vision_provider,'comps':cfg.comps_provider,
                            'ebay_configured':ebay_search is not None,
                            'sold_comps_configured':sold_provider is not None,
                            'active_gate_enabled':cfg.active_gate_enabled}

@app.get('/ready')
async def ready():
    if cfg.api_auth_required and not cfg.api_access_key:
        raise HTTPException(503,'API access key is not configured.')
    if ebay_search is None:
        raise HTTPException(503,'Live eBay Browse credentials are not configured.')
    return {'ready':True}
