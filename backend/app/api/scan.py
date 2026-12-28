import asyncio, base64, hashlib, io, logging, time, uuid
import binascii
import re
from decimal import Decimal
from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from PIL import Image, UnidentifiedImageError
from pydantic import ValidationError
from app.schemas.scan import ScanDecision, ScanInput, ScanEnvelope, SoldIdentity, ActiveGateSummary
from app.services.ebay import EbaySearchProvider
from app.services.pricing_engine import price_summary
from app.services.recognition import comparable_listing, condition_matches, normalize_ocr_query, ocr_query_candidates, recognition_tokens, verify_identity, visual_category_listing_matches, visual_category_query, visual_consensus_query, visual_label_category, visual_market_category
from app.services.active_gate import evaluate_active_gate
from app.services.vision_fallback import VisionFallbackProvider

JUNK = ('box only','manual only','replacement','for parts','broken','cord only','read only')
MATERIAL_VARIANT_PATTERN = r'\b(?:\d+\s?(?:gb|tb|ml|oz)|\d+(?:st|nd|rd|th)?\s?gen(?:eration)?|usb\s?c|lightning)\b'
log=logging.getLogger('copilot.sold_comps')


def _validated_sold_rows(items, identity: str):
    """Apply identical identity, variant and junk checks to cold and cached sales."""
    required = recognition_tokens(identity)
    variants = set(re.findall(MATERIAL_VARIANT_PATTERN, identity.casefold()))
    return [item for item in items
            if item.title
            and not any(word in item.title.casefold() for word in JUNK)
            and required.issubset(recognition_tokens(item.title))
            and variants.issubset(set(re.findall(MATERIAL_VARIANT_PATTERN, item.title.casefold())))
            and comparable_listing(identity, item.title, 'other')]


def _image(data: bytes | None) -> bytes | None:
    if data is None: return None
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.format != 'JPEG' or max(source.size) > 640: raise ValueError
            source.verify()
        if len(data) > 160_000: raise ValueError
        return data
    except (ValueError, UnidentifiedImageError):
        raise HTTPException(422, 'Image must be a JPEG no larger than 640px and 160KB.')


def create_scan_router(ebay: EbaySearchProvider | None, fallback: VisionFallbackProvider,
                       sold_comps=None, *, active_gate_enabled: bool = False,
                       active_to_sold_factor: float = .80) -> APIRouter:
    router = APIRouter(prefix='/api/v1')

    @router.post('/scan', response_model=ScanEnvelope)
    async def scan(request: Request):
        started = time.perf_counter()
        if request.headers.get('content-type','').startswith('multipart/form-data'):
            form = await request.form()
            upload = form.get('image')
            retry_upload = form.get('retry_image')
            raw = await upload.read() if upload else None
            retry_raw = await retry_upload.read() if retry_upload else None
            fields = {key: value for key, value in form.items() if key not in ('image', 'retry_image')}
            import json
            try:
                for key in ('barcodes','ocr','visual_labels'):
                    if key in fields and isinstance(fields[key],str): fields[key] = json.loads(fields[key])
            except (json.JSONDecodeError, TypeError) as exc:
                raise HTTPException(422, 'Array form fields must contain valid JSON.') from exc
            try:
                payload = ScanInput.model_validate({**fields,
                    'image_base64':base64.b64encode(raw).decode() if raw else None,
                    'retry_image_base64':base64.b64encode(retry_raw).decode() if retry_raw else None})
            except ValidationError as exc:
                raise HTTPException(422, jsonable_encoder(exc.errors())) from exc
        else:
            try:
                payload = ScanInput.model_validate(await request.json())
            except ValidationError as exc:
                raise HTTPException(422, jsonable_encoder(exc.errors())) from exc
            try:
                raw = base64.b64decode(payload.image_base64, validate=True) if payload.image_base64 else None
                retry_raw = base64.b64decode(payload.retry_image_base64, validate=True) if payload.retry_image_base64 else None
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(422, 'Image fields must use valid base64.') from exc
        image = _image(raw)
        retry_image = _image(retry_raw)
        if ebay is None:
            raise HTTPException(503,'Live eBay Browse credentials are not configured.')
        hints = [hint for hint in payload.ocr if hint.confidence >= .55]
        gtin = next(iter(payload.barcodes),None)
        typed_query = normalize_ocr_query(payload.search_query or '')

        branches = {}
        branch_queries = {}
        browse_calls = 0
        discovery_deadline = time.perf_counter() + 1.8

        async def browse(kind, value):
            nonlocal browse_calls
            remaining = discovery_deadline - time.perf_counter()
            if browse_calls >= 4 or remaining < .15:
                return []
            browse_calls += 1
            try:
                method = ebay.by_gtin if kind == 'gtin' else ebay.by_image if kind == 'image' else ebay.by_keywords
                result = await asyncio.wait_for(method(value), timeout=min(.9, remaining))
                return result if isinstance(result, list) else []
            except Exception:
                return []

        identity_found = False
        image_task = None
        if typed_query:
            branch_queries['query'] = typed_query
            branches['query'] = await browse('query', typed_query)
            branches['query'] = [row for row in branches['query']
                                 if comparable_listing(typed_query, row.get('title', ''), 'other')]
            identity_found = bool(verify_identity('query', typed_query, branches['query'])[0])
        else:
            direct_specs = ([('gtin', gtin)] if gtin else [])
            direct_specs += [(item['kind'], item['query']) for item in ocr_query_candidates(payload.ocr)]
            for index, (kind, query) in enumerate(direct_specs):
                branch_queries[kind] = query
                direct_task = asyncio.create_task(browse(kind, query))
                if index == 0 and image and len(direct_specs) > 1:
                    await asyncio.wait({direct_task}, timeout=min(.25, max(0, discovery_deadline-time.perf_counter())))
                    if not direct_task.done():
                        image_task = asyncio.create_task(browse('image', image))
                branches[kind] = await direct_task
                if verify_identity(kind, query, branches[kind])[0]:
                    identity_found = True
                    break
            if not identity_found and image:
                if image_task is None:
                    image_task = asyncio.create_task(browse('image', image))
                branches['image'] = await image_task
            elif image_task is not None:
                image_task.cancel()
                await asyncio.gather(image_task, return_exceptions=True)
        verified = {kind: verify_identity(kind, branch_queries.get(kind, ''), branches.get(kind, []))
                    for kind in ('gtin','model','query','ocr')}
        selected_kind = next((kind for kind in ('gtin','model','query','ocr') if verified[kind][0]),None)
        title = verified[selected_kind][0] if selected_kind else None
        if selected_kind:
            accepted_ids = set(verified[selected_kind][1])
            branches[selected_kind] = [row for index, row in enumerate(branches.get(selected_kind, []))
                                       if str(row.get('itemId') or row.get('legacyItemId') or f'{selected_kind}-{index}-{row.get("title", "")}') in accepted_ids]
        confidence = 1.0 if selected_kind == 'gtin' else .88 if selected_kind in ('model','query') else .70 if selected_kind == 'ocr' else 0.0
        identity_level = {'gtin':'gtin','model':'model','query':'query','ocr':'ocr'}.get(selected_kind, 'none')
        identity_confirmed = selected_kind in ('gtin', 'model', 'query', 'ocr') and bool(title)
        if not title and branches.get('image'):
            unique_visual={str(row.get('itemId') or row.get('legacyItemId')):row
                           for row in branches['image'] if row.get('itemId') or row.get('legacyItemId')}
            visual_rows=list(unique_visual.values())
            visual_titles=[row.get('title','') for row in visual_rows]
            consensus = visual_consensus_query(visual_titles)
            if not consensus and retry_image and retry_image != image and browse_calls < 4:
                retry_rows = await browse('image', retry_image)
                if retry_rows:
                    branches['retry_image'] = retry_rows
                    retry_unique={str(row.get('itemId') or row.get('legacyItemId')):row
                                  for row in retry_rows if row.get('itemId') or row.get('legacyItemId')}
                    retry_titles = [row.get('title', '') for row in retry_unique.values()]
                    retry_consensus = visual_consensus_query(retry_titles)
                    if retry_consensus and not consensus:
                        branches['image'] = retry_rows
                        visual_titles = retry_titles
                        consensus = retry_consensus
            category = (visual_market_category(visual_rows) or
                        visual_label_category(visual_titles, [hint.model_dump() for hint in payload.visual_labels]))
            if consensus:
                title, selected_kind, confidence, identity_level = consensus, 'image', .55, 'visual'
            elif category:
                title, selected_kind, confidence, identity_level = category, 'image', .45, 'category'
            else:
                category = visual_category_query(visual_titles)
                if category:
                    title, selected_kind, confidence, identity_level = category, 'image', .45, 'category'

        # A specific visual consensus is a candidate. Require an independent
        # keyword result whose titles support every consensus term before it
        # can unlock valuation.
        if selected_kind == 'image' and title and identity_level == 'visual':
            visual_query=title
            corroboration=await browse('query',visual_query)
            canonical,accepted_ids,conflict=verify_identity('query',visual_query,corroboration)
            if canonical and not conflict:
                branches['query']=[row for index,row in enumerate(corroboration)
                                   if str(row.get('itemId') or row.get('legacyItemId') or f'query-{index}-{row.get("title", "")}') in set(accepted_ids)]
                branch_queries['query']=visual_query
                title,selected_kind,confidence,identity_level,identity_confirmed=canonical,'query',.70,'query',True

        all_listings = []
        seen_listing_ids = set()
        for kind in ('gtin','model','query','ocr','image','inferred'):
            for index,row in enumerate(branches.get(kind, [])):
                price = row.get('price', {})
                if price.get('currency') != 'USD' or not row.get('title'):
                    continue
                try:
                    price_cents = round(float(price.get('value', 0)) * 100)
                except (TypeError, ValueError):
                    continue
                if price_cents <= 0:
                    continue
                listing_id = str(row.get('itemId') or row.get('legacyItemId') or f'{kind}-{index}-{row["title"]}')
                if listing_id in seen_listing_ids:
                    continue
                seen_listing_ids.add(listing_id)
                all_listings.append({'id': listing_id, 'title': row['title'],
                                     'condition': row.get('condition') or 'Unknown',
                                     'price_cents': price_cents, 'url': row.get('itemWebUrl'),
                                     'image': (row.get('image') or {}).get('imageUrl')})

        merged = {}
        for kind in ('gtin','model','query','ocr','image','inferred'):
            for index,row in enumerate(branches.get(kind,[])):
                key = str(row.get('itemId') or row.get('legacyItemId') or f'{kind}-{index}-{row.get("title","")}')
                if row.get('price',{}).get('currency') != 'USD': continue
                if any(word in row.get('title','').lower() for word in JUNK): continue
                if title and kind != 'gtin':
                    if identity_level == 'category':
                        if not visual_category_listing_matches(title,row.get('title',''),row.get('categories')): continue
                    elif not comparable_listing(title,row.get('title',''),'other'):
                        continue
                merged.setdefault(key,row)
        matched_rows=list(merged.values())
        rows=[row for row in matched_rows if condition_matches(row.get('condition'), payload.condition)]
        if selected_kind is None:
            confidence = 0
        if not title:
            # Raw visual search hits are candidates, not comparables, until an
            # item identity has been established.
            rows=[]
            matched_rows=[]

        sold_identity = SoldIdentity(canonical_query=title or 'unconfirmed', gtin=gtin if selected_kind == 'gtin' else None)
        cached_sold_lookup = None
        if sold_comps is not None and identity_confirmed and title and hasattr(sold_comps, 'get_cached'):
            cached_sold_lookup = await sold_comps.get_cached(sold_identity)
        gate_summary = None
        gate_skip = False
        if identity_confirmed and selected_kind and title and sold_comps is not None:
            winning_rows = branches.get(selected_kind, [])
            gate_summary, proposed_skip = evaluate_active_gate(
                winning_rows, identity=title, condition=payload.condition,
                purchase_price=Decimal(str(payload.purchase_price)) if payload.purchase_price is not None else None,
                fee_pct=Decimal(str(payload.platform_fee_pct)), fixed_fee=Decimal(str(payload.fixed_fee)),
                outbound_shipping=Decimal(str(payload.est_shipping)), reserve=Decimal(str(payload.condition_reserve)),
                target_roi=Decimal(str(payload.target_roi_pct)), target_profit=Decimal(str(payload.target_profit_usd)),
                factor=Decimal(str(active_to_sold_factor)))
            gate_skip = active_gate_enabled and proposed_skip and cached_sold_lookup is None
        sold_rows=[]
        cache_age_seconds = None
        sold_lookup_outcome = 'not_attempted'
        sold_lookup_source = 'none'
        if cached_sold_lookup is not None:
            sold_rows = cached_sold_lookup.items
            sold_lookup_source = cached_sold_lookup.source
            cache_age_seconds = cached_sold_lookup.cache_age_seconds
            sold_lookup_outcome = cached_sold_lookup.outcome
        elif sold_comps is not None and identity_confirmed and title and not gate_skip:
            try:
                if hasattr(sold_comps, 'lookup'):
                    lookup = await sold_comps.lookup(sold_identity)
                    sold_rows = lookup.items
                    sold_lookup_source = lookup.source
                    cache_age_seconds = lookup.cache_age_seconds
                    sold_lookup_outcome = lookup.outcome
                else:
                    sold_rows = await sold_comps.search(title)
                    sold_lookup_source = 'sold_api'
                    sold_lookup_outcome = 'sold_api_success' if sold_rows else 'no_match'
            except Exception as exc:
                name = type(exc).__name__
                sold_lookup_outcome = ('rate_limited' if 'RateLimited' in name else 'timeout' if 'Timeout' in name
                                       else 'invalid_response' if 'InvalidResponse' in name else 'unavailable')
                log.warning('sold comps unavailable: %s', name)
                sold_rows=[]

        # Cache hits must pass the same checks as fresh provider results. A cache
        # entry is not evidence that a sale belongs to this exact identity.
        if identity_confirmed and title:
            sold_rows = _validated_sold_rows(sold_rows, title)

        selected_sold=[item for item in sold_rows if condition_matches(item.condition,payload.condition)]
        pricing_basis='sold' if selected_sold else 'active_asking'
        pricing_rows=(selected_sold if selected_sold else rows) if identity_confirmed else []
        if gate_skip and selected_kind:
            # The gate evaluates only its winning identity branch. Do not let a
            # broader merged branch alter the price basis after the gate skips.
            pricing_rows = [row for row in branches.get(selected_kind, [])
                            if condition_matches(row.get('condition'), payload.condition)
                            and comparable_listing(title, row.get('title', ''), 'other')
                            and row.get('price', {}).get('currency') == 'USD']
        vision_fallback_invoked = False
        if len(pricing_rows) < 3 or confidence < .65 or identity_level in ('visual','category'):
            await fallback.identify(image or b'', [hint.text for hint in hints])
            vision_fallback_invoked = True
        low_confidence = len(pricing_rows) < 3 or confidence < .65 or identity_level in ('visual','category')
        active_factor = (Decimal('1') if selected_sold else
                         Decimal(str(active_to_sold_factor)) if sold_comps is not None else None)
        source = ('active_gate_skip' if gate_skip else
                  sold_lookup_source if selected_sold else
                  'active_fallback' if sold_comps is not None and identity_confirmed and rows else
                  'active_only' if identity_confirmed and rows else 'none')
        if source == 'active_fallback' and sold_lookup_outcome != 'no_match':
            low_confidence = True
        if sold_lookup_source == 'sold_cache' and cache_age_seconds is not None and cache_age_seconds >= 7 * 86400:
            low_confidence = True
        if source == 'active_gate_skip':
            low_confidence = True
        prices=([Decimal(str(item.price)) for item in pricing_rows] if pricing_basis=='sold'
                else [Decimal(str(row['price']['value'])) for row in pricing_rows])
        pricing=price_summary(prices,fee_pct=Decimal(str(payload.platform_fee_pct)),
                              fixed_fee=Decimal(str(payload.fixed_fee)),shipping=Decimal(str(payload.est_shipping)),
                              target_roi=Decimal(str(payload.target_roi_pct)),
                              purchase_price=Decimal(str(payload.purchase_price)) if payload.purchase_price is not None else None,
                              condition_reserve=Decimal(str(payload.condition_reserve)),
                              target_profit=Decimal(str(payload.target_profit_usd)),
                              sale_price_factor=active_factor)
        if gate_skip:
            # A gate skip is a decisive low-margin result when a buy price is
            # known. Keep the normal pending state when the user hasn't entered it.
            pricing['verdict'] = 'NO' if payload.purchase_price is not None else None
        condition_options=[]
        for condition_option in ('used','new','open box','refurbished'):
            option_rows=[row for row in matched_rows if identity_confirmed and condition_matches(row.get('condition'),condition_option)]
            option_sold=[item for item in sold_rows if identity_confirmed and condition_matches(item.condition,condition_option)]
            option_basis='sold' if option_sold else 'active_asking'
            option_prices=([Decimal(str(item.price)) for item in option_sold] if option_sold
                           else [Decimal(str(row['price']['value'])) for row in option_rows])
            option_factor=(Decimal('1') if option_sold else
                           Decimal(str(active_to_sold_factor)) if sold_comps is not None else None)
            option_pricing=price_summary(option_prices,
                                         fee_pct=Decimal(str(payload.platform_fee_pct)),
                                         fixed_fee=Decimal(str(payload.fixed_fee)),
                                         shipping=Decimal(str(payload.est_shipping)),
                                         target_roi=Decimal(str(payload.target_roi_pct)),
                                         purchase_price=None,
                                         condition_reserve=Decimal(str(payload.condition_reserve)),
                                         target_profit=Decimal(str(payload.target_profit_usd)),
                                         sale_price_factor=option_factor)
            option_source=(sold_lookup_source if option_sold else
                           'active_fallback' if sold_comps is not None and option_rows else
                           'active_only' if option_rows else 'none')
            option_reason=('provisional_sold' if option_sold and len(option_sold) < 3 else
                           'sold_comps' if option_sold else
                           'active_fallback' if option_source == 'active_fallback' else
                           'active_only' if option_source == 'active_only' else 'no_comps')
            option_low=(len(option_sold if option_sold else option_rows) < 3 or
                        (option_source == 'active_fallback' and sold_lookup_outcome != 'no_match') or
                        (option_source == 'sold_cache' and cache_age_seconds is not None and cache_age_seconds >= 7 * 86400))
            condition_options.append({'condition':condition_option,
                                      'comp_count':option_pricing['comp_count'],
                                      'p25':float(option_pricing['p25']) if option_pricing['p25'] is not None else None,
                                      'p75':float(option_pricing['p75']) if option_pricing['p75'] is not None else None,
                                      'median':float(option_pricing['median']) if option_pricing['median'] is not None else None,
                                      'pricing_basis':option_basis,
                                      'valuation_source':('active_gate_skip' if gate_skip and condition_option == payload.condition else option_source),
                                      'confidence_reason':('active_gate' if gate_skip and condition_option == payload.condition else option_reason),
                                      'cache_age_seconds':cache_age_seconds if option_source == 'sold_cache' else None,
                                      'low_confidence':option_low or (gate_skip and condition_option == payload.condition),
                                      'estimated_sale_price':float(option_pricing['estimated_sale_price']) if option_pricing.get('estimated_sale_price') is not None else None})
        sold_listings=[{'id':f'sold-{index}-{item.title[:40]}','title':item.title,
                        'condition':item.condition or 'Unknown','price_cents':round(item.price*100),
                        'url':item.url,'sold_at':item.sold_at}
                       for index,item in enumerate(sold_rows)]
        confidence_reason=('active_gate' if gate_skip else
                           'stale_sold_cache' if source == 'sold_cache' and cache_age_seconds is not None and cache_age_seconds >= 7 * 86400 else
                           'provisional_sold' if selected_sold and len(selected_sold) < 3 else
                           'sold_comps' if selected_sold else
                           'active_fallback' if source == 'active_fallback' else
                           'active_only' if source == 'active_only' else
                           'identity_unconfirmed' if not identity_confirmed else 'no_comps')
        if not identity_confirmed:
            gate_summary = ActiveGateSummary(status='not_run', eligible_active_count=0,
                active_to_sold_factor=active_to_sold_factor, reason='identity_unconfirmed')
        result=ScanDecision(title=title,verdict=pricing['verdict'],identity_level=identity_level,
                            identity_confirmed=identity_confirmed,
                            condition_reserve=payload.condition_reserve,pricing_basis=pricing_basis,confidence=confidence,
                            low_confidence=low_confidence,comp_count=pricing['comp_count'],
                            p25=pricing['p25'],median=pricing['median'],p75=pricing['p75'],
                            max_buy_price=pricing['max_buy_price'],estimated_profit=pricing['estimated_profit'],
                            fallback_invoked=vision_fallback_invoked,elapsed_ms=round((time.perf_counter()-started)*1000),
                            listings=all_listings,sold_listings=sold_listings,
                            condition_options=condition_options, valuation_source=source,
                            confidence_reason=confidence_reason, active_gate=gate_summary,
                            cache_age_seconds=cache_age_seconds if source == 'sold_cache' else None,
                            estimated_sale_price=(float(pricing['estimated_sale_price'])
                                                  if pricing.get('estimated_sale_price') is not None else None),
                            sold_lookup_outcome=sold_lookup_outcome)
        return ScanEnvelope(scan_id=uuid.uuid4().hex,result=result)

    return router
