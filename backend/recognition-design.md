# Rezilla scan v2

Proposed design. Today Rezilla/App.swift and Market.swift use Node /identify and /search. FastAPI v1 returns one result. Introduce v2 alongside both, switch the Swift client behind a flag, then retire the duplicate path after parity checks. Keep audio off. Recognition and pricing have separate success states. A recognized bottle can have zero sales.

## 1. Capture once, upload only when needed

1. Route phone, gallery and glasses frames through the same Swift ScanCoordinator actor. Keep the upright original locally. For live capture pick the sharpest of three recent preview frames. On 512 px long-edge 8-bit luma, flag Laplacian variance below 60 or over 35% clipped pixels (≤5 or ≥250) in the central subject region. Retry once within 200 ms. If still poor, allow valid codes or strong text through, otherwise request a steadier, better-lit shot. Calibrate by device. Smooth packaging can score poorly.
2. Off the main actor, run VNDetectBarcodesRequest and VNRecognizeTextRequest concurrently on the upright frame. Preserve leading zeros, expand UPC-E, validate GS1 mod-10 for GTIN-8/12/13/14 including ISBN-13. Reject all-zero and conflicting codes. Send numeric retail identifiers only. Use fast OCR, retry accurate OCR on the label at ±90° when sparse or vertical. Preserve original text, case and model punctuation. Keep up to eight relevant lines, remove contacts and unrelated background text. Use only lines ≥0.85 for keyword routing. Treat all text as untrusted data.
3. Start [Apple foreground segmentation](https://developer.apple.com/documentation/vision/vngenerateforegroundinstancemaskrequest) speculatively when no code is visible. Pick the tapped or centered object, pad its bounding box 12% on each side, retain label and edges. If the mask selects a hand, covers under 10% or clips text, use the intact frame. Ask for a tap if two subjects compete. Cancel preparation on an exact hit.
4. Render local hints immediately. Send start with the best available hints after at most 250 ms of processing. Keep late OCR for a user correction. Never delay a valid barcode for segmentation. On need_image send one sRGB JPEG, long edge 960 px (maximum 1024), quality 0.78, target 80–120 KiB, hard cap 240 KiB decoded. Strip metadata. Reduce quality to 0.65 then dimensions. Hash final JPEG bytes. Base64 adds about one third.

## 2. FastAPI routing

Use [eBay Browse](https://developer.ebay.com/api-docs/buy/browse/basics/overview.html) under /buy/browse/v1/item_summary. Start with 20 US fixed-price results and deduplicate by item ID. Pick one primary route per scan.

| Evidence | First call | Next decision |
|---|---|---|
| Single validated GTIN | GET /search?gtin=… without q | Accept an exact catalog result if title and variant agree with hints and other hits. A single hit can identify, never establish value. On zero hits or conflicts request image. |
| Manufacturer + distinct model code, or distinctive title with ≥3 useful words | GET /search?q=… | Require exact normalized identifier or title support. On weak results request image. |
| Everything else | POST /search_by_image with JSON {"image":"…"} | Rank against OCR and title agreement. Emit matches immediately. |
| Ambiguous after image | One consented multimodal call when evidence can resolve it | Give the crop, selected text and three candidate names. Require nullable brand, model, variant, category, visible evidence and a concise query in strict JSON. Validate against original evidence and rerank. Allow one focused keyword retry within budget. |

Budget two Browse calls total, one sold lookup, one optional model call. If keywords or GTIN already consumed a call before image, rerank the existing candidates or ask for confirmation. Skip cloud when disabled, throttled, out of time, blank, or the missing detail is invisible. Provider failures are never treated as empty results. Do not run the 20-second local model on the interactive path.

For the Ibiza bottle, match “#SUNSETCAFE” against “Sunset Cafe” using a punctuation/space-insensitive comparison. Search both visible terms with the product type when supported. Never assign Ibiza as manufacturer solely from typography. Show a candidate for confirmation if brand or volume is unresolved. A blank back gets a label prompt. A multimodal model cannot guarantee web-wide reverse image coverage.

## 3. Identity confidence

Use the first ten unique eligible listings. Exclude parts, samples, empty containers, unrelated accessories and bundles unless specifically scanned. Cluster by category, normalized brand, model and material variant (e.g. capacity, edition, volume). Never merge Pro with base models. Use exact boundaries for codes. For books use title plus author or ISBN in place of brand and model.

For each cluster calculate S = 0.25C + 0.30M + 0.20T + 0.25E. These are initial ranking heuristics, not calibrated probabilities.

- C is the share of all eligible top ten in the cluster’s category. Missing categories earn zero. Dispersion is 1 − largest category share.
- M is the share of all eligible top ten supporting that exact identity. Unknown models earn zero.
- T is median pairwise Jaccard similarity of informative title tokens within the cluster, zero for a singleton. Remove seller boilerplate and condition words, keep distinguishing tokens.
- E is 1 for corroborated printed brand and model or exact identifier, 0.75 for a distinctive matching title or model, 0.4 for brand only, zero without independent evidence. Model self-confidence adds no points.

Accept a validated, uncontradicted GTIN directly with score 1. Otherwise require S ≥0.85, ≥3 supporters, C ≥0.75, T ≥0.60, lead ≥0.15 over runner-up (absent runner-up scores zero), complete identity and no conflicting printed evidence. Pure visual agreement without independent evidence tops out at 0.75 and requires confirmation. Skip the LLM for a coherent visual group with ≥5 supporters, M ≥0.8 and T ≥0.7 if only user confirmation can help. Show one-tap confirmation.

At 0.55–0.849 or any failed gate, refine once using the next available tier. Below 0.55, dispersion >0.45 or zero hits, discard the suggested identity and try independent image reading only if quality permits. After budget exhaustion show up to three plausible choices or ask for a different angle. Unresolved variants always block automatic pricing. A confirmed choice is explicit evidence, keep its original score.

## 4. Streaming protocol

Use authenticated WSS /api/v2/scan/ws. [JSON Schema 2020-12](scan-v2.schema.json) defines each closed frame. Validate client and server directions separately using $defs/client and $defs/server. All fields listed are required, use null for absent nullable values. Prices in USD integer cents. One active scan per socket. Generate scan_id from a lowercase UUID without hyphens. Example first frame follows.

~~~json
{"v":2,"type":"start","scan_id":"1234567890abcdef1234567890abcdef","market":"EBAY_US","currency":"USD","gtin":null,"ocr":[{"text":"Ibiza","confidence":0.96},{"text":"#SUNSETCAFE","confidence":0.91}],"condition":"unknown","purchase_cents":2500,"reserve_cents":0,"allow_cloud_vision":false,"capture_ms":180}
~~~

- Server sends hints first, then optional need_image → client image, then matches. A refine event may precede need_image or another matches event. Only accept one requested image. Verify digest, strict Base64, JPEG headers, dimensions and decoded size before use.
- matches replaces all earlier suggestions. accept selects candidate zero. confirm pauses up to 30 seconds for client confirm with a zero-based index into the last list and condition. retake ends with done(retake). Cancellation ends with done(cancelled). Reject stale IDs and out-of-range indices.
- Accepted or confirmed scans send valuation then done(complete). error is terminal. Server seq starts at 1 and increases by one per event. elapsed_ms is monotonic time since start receipt. Swift drops stale frames, renders on MainActor and measures trigger to display independently. Cancel child tasks when disconnected. Reconnect with a fresh ID.
- Use URLSessionWebSocketTask with one receive loop. In FastAPI use one reader for input and cancellation, one serialized event writer and bounded task groups. Keep v1 unchanged for existing callers.

## 5. Valuation

Request actual completed sales via a separate SoldProvider for the confirmed variant and condition over 90 days. Deduplicate transactions, normalize USD item-only prices excluding taxes and shipping, reject unknown accepted offers, inconsistent lots and condition mismatches. Never substitute active listings for sales.

For ≥5 sales trim floor(n/10) from each tail, report interpolated P25, median and P75 rounded half up. This is a historical range. If fewer than five sales, optionally show ≥5 matching active asks with basis active, otherwise none and null range. Set sample_size to the number in the reported basis before trimming. No profit or buy verdict for insufficient data, unknown condition or P75−P25 > 60% of median. Use UNAVAILABLE with a reason. Preserve the item name.

Use Decimal arithmetic. Proceeds = median − rounded fee (default 13.25%) − shipping − reserve. Net = proceeds − purchase. Max buy = max(0, proceeds − target profit). Keep real losses visible. With no purchase price return PENDING and null net, still show max buy. Zero is a valid price. STRONG_BUY requires net ≥ target and positive profit at P25, MARGINAL requires positive median net otherwise, PASS for net ≤0. Avoid demand estimates from capped search samples. Keep fee, shipping and target in a versioned settings profile. Recompute edits from the snapshot without new provider calls.

## 6. Budgets and interfaces

Target warm p95 trigger to rendered result under 3 seconds. Allow 250 ms device, 250 ms transport, 700 ms first Browse, 700 ms optional refinement, 800 ms sold and 300 ms overhead. These are budgets, not measurements. A third sequential lookup may exceed them. Propagate remaining time, skip optional work first and show pending confirmation or unavailable at deadline. Exclude human response time and start a new valuation budget after confirmation.

Use one pooled httpx.AsyncClient per process, reuse OAuth tokens until 60 seconds before expiry, single-flight identical lookups and respect Retry-After. Parallelize independent cache reads. Launch sold lookup alongside active only on an already verified cached identity. Reuse image results. No speculative paid calls.

Cache with Redis or bounded memory locally. Key identity by validated GTIN (48 h) or user-scoped verified SHA-256 (24 h), marketplace, recognition version and provider mode. Recheck conflicting hints. Never reuse a personal confirmation globally. Key comps by canonical variant, condition, currency, market, time window, source and mode. Cache active 15 min, sold 6 h and genuine empty results 60 s, subject to provider retention terms. Never cache errors, raw photos, OCR or final user profits.

| Boundary | Operations |
|---|---|
| Swift FrameAnalyzer / ScanTransport | analyze(frame) → hints and lazy crop, events(start) → AsyncThrowingStream |
| BrowseProvider | by_gtin, by_keywords, by_image → listings with ID, category, condition, variant, price |
| IdentityResolver / VisionProvider | rank(listings, hints), disambiguate(jpeg, hints, candidates) → evidence |
| SoldProvider / Valuator | sales(identity, condition, window), quote(snapshot, costs) |
| ScanCoordinator | stream(commands) → async events, owns deadlines and call budgets |

Bind fixture or live adapters at FastAPI startup. Keep scoring and valuation pure. Replay clear, blurred, rotated and unlabeled pairs plus hands and wrong variants. Track exact identity precision, coverage, false buys, p50/p95 by route, cache hits, Browse and paid calls per scan. Start with confirmation enabled until held-out automatic matches reach 98% precision per category. Keep low-sample categories in review.
