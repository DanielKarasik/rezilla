# Rezilla MVP task list

See the [native recognition plan](#native-v1-recognition-contract) for the next implementation steps.

## Done

- [x] Confirm live eBay production search returns listings.
- [x] Remove the Mac-only Qwen model so users do not need a multi-gigabyte local runtime; use deterministic defect-reserve rules and Apple Vision/eBay recognition.
- [x] Keep Yes/No results silent in the browser and iPhone app.
- [x] Clear prior defects when starting a new iPhone scan.
- [x] Migrate older saved iPhone scans that do not have a defect field.
- [x] Correct setup and behavior notes in the README.
- [x] Add a Debug-only Meta MockDeviceKit camera simulator and sample fixtures.
- [x] Add a Debug live-stream preview that renders Meta MockDeviceKit's bundled MP4 through `videoFramePublisher`.
- [x] Increase eBay Browse search depth to 100 listings and verify production searches return 100 on broad exact-model searches.
- [x] Ask for phone storage capacity when multiple sizes appear; verified iPhone 15 shows 128GB, 256GB, and 512GB choices in production results.
- [x] Identify visible product types and estimate visible condition first; fall back to eBay image search when recognition is uncertain, but require identity confirmation before pricing fallback matches.
- [x] Keep the 45-photo recognition report as a historical local-model benchmark; current recognition uses Apple Vision hints plus eBay and conservative matching.
- [x] Pass all 47 JavaScript tests, including identity, condition, draft, and capacity variant coverage.
- [x] Separate AirPods Pro 2 Lightning and USB-C comparables when both variants appear in search results.
- [x] Let browser and iPhone choose Used, New, Open box, or Refurbished comps without mixing conditions; save the selection with scan history.
- [x] Block browser estimates when recognition only found a broad category or unresolved model.
- [x] Add editable listing drafts to browser and iPhone with a reviewed handoff to eBay.
- [x] Show returned eBay listings for the selected condition in a scrollable browser and iPhone list, separate from the listings used for pricing.
- [x] Keep the selected condition as primary; report alternative-condition comp counts and separate Yes/No verdicts.
- [x] Use SoldComps.io historical sales for FastAPI valuations when configured; fall back to active eBay asks when sold data is unavailable, preserve condition matching, and attribute sold data in the iPhone app.
- [x] Calculate provisional condition-specific estimates from one or two exact-condition listings; show Yes/No with the matching count and a low-confidence label. Show no comps when none match.
- [x] Keep a pending verdict distinct from a real No: prompt for buy price when comps exist, and show No comps when none qualify.
- [x] Make the production Node route automatically search a detected visual title, match title comps, and recalculate Yes/No when the buy price is typed.
- [x] Apply the user's selected condition to backend eBay comps and deduct the client-computed defect reserve from profit and maximum buy price.
- [x] Add regression tests for condition matching, condition filtering, reserve math, and pending/no-comps verdicts.
- [x] Align iOS and FastAPI verdicts on the configured minimum dollar-profit goal; show an outlier-trimmed price range beside the median.
- [x] Create `PROJECT.md` with current architecture, behavior, commands, constraints, and verification status.

## Current validation status

- [x] Backend suite passes (68 tests), including identity-gate, OCR query, visual corroboration, retry-image, SoldComps cache, active gate and paid-call routing coverage.
- [x] Node suite passes (47 tests). Xcode Simulator and generic iPhone builds pass.
- [x] Verified one live SoldComps.io request through the phone-facing FastAPI service: the fragrance query returned one New sale at $119, marked low confidence, plus seven separate active eBay listings.
- [x] Rebuilt, installed, and launched the SoldComps-aware iPhone app on the connected iPhone 17 Pro Max.
- [x] Automatically run a keyword marketplace search from an inferred visual title/category; the user no longer has to tap Search after a scan.
- [x] Always render FastAPI scan summaries and recalculate Yes/No immediately when the buy price is entered after scanning.
- [x] iOS Simulator build passes with Xcode 27.3.
- [x] Latest Debug build installed and launched on the connected iPhone.
- [x] Build and launch the app in Simulator; the MockDeviceKit stream produced 7 frames and a valid JPEG capture.
- [x] Run a full MockDeviceKit capture-to-eBay scan in Simulator: 7 camera frames, a valid JPEG, and 76 eBay listings; the uncertain plant result correctly stayed unpriced.
- [x] Verify the Simulator sample Yes screen shows profit, max buy, median, fee, shipping, and a four-listing price range.
- [x] Verify the live mock scan with unresolved identity shows possible visual matches and no verdict.
- [ ] Manually exercise a negative verdict, condition edits, and history in the interactive UI.
- [x] Build, install, and launch Debug on the connected iPhone 17 Pro Max.
- [ ] Validate camera, network scan, defect entry, history, and silent verdict behavior on a real iPhone; devicectl cannot capture this device screen.
- [ ] Validate real Ray-Ban registration and capture with physical glasses. The project still has the development Meta app ID placeholder.

## Native v1 recognition contract

Planned work only. See [current behavior and bottlenecks](PROJECT.md#native-recognition-audit-2026-12-27). This section supersedes historical completion claims for native recognition. Keep Node, v2, legacy, DAT registration and pricing formulas out of scope. The numeric retry and timing limits below are initial engineering budgets to measure on device.

### Wire format

Use `POST /api/v1/scan`. Preserve `backend/app/schemas/scan.py` names and defaults. Below, `?` means nullable, brackets denote arrays, and fields with defaults may be omitted. All monetary inputs and summary outputs are finite USD numbers. Only listing prices use integer cents.

```text
ScanInput {
  image_base64: JPEG? = null, retry_image_base64: JPEG? = null,
  search_query: string[0..180]? = null, barcodes: string[]{0..8} = [],
  ocr: OCRHint[]{0..20} = [], visual_labels: VisualHint[]{0..8} = [],
  condition: Condition = "used", purchase_price: number? = null,
  condition_reserve: number = 0, platform_fee_pct: number = 0.1325,
  fixed_fee: number = 0.40, est_shipping: number = 8,
  target_roi_pct: number = 0.50, target_profit_usd: number = 0
}
Condition = "used" | "new" | "open box" | "refurbished"
OCRHint {
  text: string[1..180], confidence: number[0..1],
  type: "raw" | "brand" | "model" | "part" | "rn" | "isbn" = "raw",
  region: "foreground" | "label" | "frame" | "unknown" = "unknown",
  group: integer[0..19] = 0, line: integer[0..19] = 0
}
VisualHint { label: string[1..100], confidence: number[0..1] }
```

- New inputs are retry image and hint region/group/line. Group identifies one spatial block within a region, line is zero-based reading order. Legacy hints retain array order on ties. Only primary image, nonempty barcodes/OCR or nonblank query satisfy the existing input requirement. Retry requires primary. Each JPEG is strict base64, ≤640 px longest edge and ≤160,000 decoded bytes. Multipart uses binary `image` and optional `retry_image` instead, JSON strings for all three arrays, scalar form fields otherwise.
- Preserve nonnegative costs and price, reserve and profit goal ≤100000, fee fraction <1 and ROI fraction ≤10. Swift explicitly sends settings (default fee 0.15, fixed 0.40, shipping 8, ROI 0, goal 20). Zero purchase is valid. Invalid JSON, arrays, schema, base64 or images return 422 before provider calls. Missing Browse configuration returns 503. Errors use FastAPI `detail`, without image or OCR echoes.

```text
ScanEnvelope { scan_id: string, result: ScanDecision }
ScanDecision {
  title: string?, identity_level: "none"|"category"|"visual"|"gtin"|"model"|"query"|"ocr",
  identity_confirmed: bool, confidence: number[0..1], low_confidence: bool,
  verdict: "YES"|"NO"|null, estimated_profit: number?, max_buy_price: number?,
  condition_reserve: number, fallback_invoked: bool, elapsed_ms: integer,
  listings: ScanListing[], sold_listings: ScanListing[], condition_options: ConditionOption[4],
  comp_count: integer, p25: number?, median: number?, p75: number?, pricing_basis: Basis
}
Basis = "sold" | "active_asking"
ConditionOption { condition: Condition, comp_count: integer, p25: number?,
                  median: number?, p75: number?, pricing_basis: Basis }
ScanListing { id: string, title: string, condition: string, price_cents: integer>0,
              url: string?, image: string?, sold_at: string? }
```

Only `identity_confirmed` is new on output. Emit every field. Keep identity scores none 0, category .45, visual .55, GTIN 1, model/query .88, OCR .70. Record actual fallback invocation. Options follow Condition order and selected summary equals its option. `listings` contains distinct positive USD active candidates, including rejected matches. `sold_listings` contains qualified sales across conditions. Neither array length defines comp count.

| State | Required response and Swift behavior |
| --- | --- |
| Unconfirmed | false, level none/category/visual, title null or suggestion only, low_confidence true, sold_listings empty. Primary and all options have count 0, null quartiles/median. Null verdict, profit and max buy. Show **Unconfirmed** and request a readable label or model. |
| Confirmed, zero eligible selected comps | true, specific title, level gtin/model/query/ocr. Same empty primary pricing fields, low_confidence true. Show **No comps**. Other conditions may have data. |
| Confirmed, count ≥1 | Non-null quartiles, median and max buy. Missing purchase gives null profit/verdict and **Enter buy price**. Otherwise return profit and YES/NO. Counts 1–2 require low_confidence true and visible provisional count. At ≥3 use false. |

For every empty summary keep `active_asking` as the existing wire default and hide its source label. Never display an estimate from an empty summary.

### Ordered implementation and acceptance checks

Run `(cd backend && .venv/bin/python -m pytest -q)` after **each** checkbox. Keep all 42 baseline scenarios and every added test green. Add tests with the behavior they enforce. Use injected providers, recorded calls and a fake monotonic clock. No live keys in tests.

- [x] **1. Freeze fixtures.** In `backend/tests` capture the current GTIN, typed, empty, sold and mixed-condition contracts. Add reusable Browse doubles with distinct IDs for 20 unrelated titles, 13/20 and 14/20 sharing two distinctive words, plus duplicate IDs.
  - Assert `visual_consensus_query` rejects 9 titles, 13/20, one shared word and generic-only titles, and accepts 14/20. Preserve minimum 10 titles and per-token threshold `max(8, ceil(0.70 × n))` with ≥2 non-generic tokens of length ≥4. Never pool crops, inferred results or keyword hits into this denominator.

- [x] **2. Enforce the pricing boundary first.** In `api/scan.py` and `schemas/scan.py` add the output flag and one shared check before sold, primary pricing and option pricing. Default false. Until step 3, allow only verified GTIN and specific typed searches with exact supporting titles. All other evidence is candidate-only.
  - In the same change migrate the three conflicting `test_core.py` assertions. The shaker category remains unconfirmed. Specific AirPods and Spotify visual consensus can become confirmed only when a separate keyword result repeats all consensus terms. Preserve their candidate listings and ensure no keyword corroboration leaves zero comps and no verdict.

- [x] **3. Centralize identity verification in `services/recognition.py`.** Input is `(kind, query, Browse rows)`, output is `(canonical: str|null, accepted_ids: list[str], conflict: bool)`. Reject junk, accessories for a main product, samples/decants, bundles, conflicting categories, generations, capacity, connector or volume before selecting a title.
  - Require a checksum-valid 8/12/13/14-digit GTIN with a supporting GTIN lookup, an exact whole model/part code or valid ISBN, or ≥2 distinctive name tokens matching a specific product. For names require all retained terms in one title plus `ocr_title_agreement` for OCR. Allow adjacent joined words as in SUNSETCAFE. Reject category/brand alone and generic modifiers. A single exact match can suffice. A frame-only name, even with search hits, remains a suggestion.
  - Multiple incompatible variants without a selecting hint, conflicting reliable codes or contradictory label evidence return conflict, no accepted IDs and no canonical. Never let result order break a tie.
  - Use normalized verified query text as canonical, or the shortest supported cleaned product title for GTIN (lexical tie-break). Preserve Acme Radio and Ibiza Sunset Cafe positives.
  - Assert a wrong first row, “headsets”, a lone brand, mismatched 50/100 ml and conflicting capacities cannot produce a false confirmation.
  - Apply the same identity constraints to sold and active rows.

- [x] **4. Accept richer evidence.** Extend request parsing and validation per wire format for both transports.
  - Assert old JSON and multipart still work, boundary lengths pass, 181-character hint, 21 hints, 641 px, 160001 bytes, malformed retry and orphan retry each give 422 and zero calls.
  - Ignore a byte-identical second image for routing.

- [x] **5. Build a deterministic query list.** Input `OCRHint[]` → at most two distinct `{kind: model|ocr, query: string[1..100]}` records. Ignore confidence <.55. Extract only standalone codes from model/part/ISBN lines, excluding unit amounts, dates and lot/batch codes.
  - Group remaining lines by (region, group), order by line, accent-fold and normalize punctuation. Keep the highest-confidence duplicate read, preserving its position. Use existing near-duplicate handling for alphabetic noise only. Never fuzzy-merge codes or numbers. Exclude `_GENERIC_VISUAL_WORDS`, category words, “eau de parfum”, “spray”, “made in”, prices and units from name scoring. Preserve explicit variant evidence separately for verification.
  - Rank blocks by region label > foreground > unknown > frame, then distinct name token count, mean confidence and lowest group ID.
  - Emit the best qualifying block in reading order (≤8 words, drop trailing whole words to fit). Prefer a standalone code from the best code-bearing block first, then the best name if spatially compatible. If no code, allow a second spelling splitting SUNSETCAFE into Sunset Cafe when supported by another read. Never concatenate blocks or invent a brand. Reject background-only frame evidence for automatic confirmation.
  - Assert noisy stacked RAMÓN MONEGAL / Ibiza / Sunset Café / 100 ml yields “RAMON MONEGAL Ibiza Sunset Cafe”, weak text and U03 nearby VITAMIX cannot win, and repeated rotations do not create extra searches.

- [x] **6. Replace the gather barrier in `api/scan.py`.** Use the following ordered scheduler. Each provider returns Browse rows through the existing async interface. Instrument branch kind, duration, outcome and count only.

  1. A nonblank manual query runs alone, normalized, once. Photo path orders valid GTIN, then step 5 records. Start the first available lookup immediately. On miss, error or timeout advance to the next distinct lookup. If no lookup exists start primary image immediately. Otherwise start primary image after 250 ms without confirmation or when the text/code queue is exhausted, whichever comes first. At most one text/code and one image request in flight. A failed barcode cannot suppress a name.
  2. First verified direct identity consistent with supplied evidence ends discovery. Cancel and await outstanding tasks before sold lookup. A hard conflict stops unconfirmed. Image results alone never terminate a pending stronger lookup. Evaluate each distinct-ID image set independently, specific consensus before category. If primary lacks specific consensus and direct probes are exhausted, try the alternate image once. Prefer specific over category, primary on ties. Disagreeing specific suggestions remain unresolved. A specific visual consensus may trigger one keyword lookup. Promote it to confirmed only if the title verifier finds every consensus term in supporting titles. No generic category expansion. Dedupe by normalized query and listing ID, excluding rows without stable IDs from votes. Never rerun the same search.
  3. Cap at four Browse calls total including GTIN, retries and inferred searches. Reserve room for primary image when present. Each call gets ≤900 ms including auth. End discovery by 1800 ms from route entry, sold by 2800 ms, target response by 3000 ms against the 3500 ms Swift timeout. Skip new work with <150 ms remaining in its stage. Cancel on disconnect/deadline, consume partial successes and leave unresolved results unpriced. No automatic retry of 429s.
  - Assert a 100 ms verified OCR hit makes one keyword and zero image calls, slow OCR starts image at 250 ms, a fast image miss cannot mask later OCR, GTIN miss reaches label, and deadline leaves no pending jobs. Twenty unrelated hits with no hints or alternate give one image, no keyword, zero sold and no verdict.

- [x] **7. Bound SoldComps and pricing.** Only confirmed nonblank canonical names with server `COPILOT_SOLD_COMPS_API_KEY` and remaining budget reach `CachedSoldComps`. Skip missing configuration, conflicts and cancellations.
  - Cache by existing normalized query across prices and conditions (default 172800 s). Coalesce concurrent misses per key.
  - Assert one cold HTTP GET with `q=canonical, site=EBAY_US, limit=20`, ≤20 stored sales, zero HTTP calls on warm hits including cached empty results, no error caching and no extra request per option. A pending price still needs comps for max buy.
  - Keep flagged, unknown-offer, invalid price/currency and mismatched identity rows out.
  - For each condition independently exclude unknown conditions, prefer matching sales, else active asks on empty, timeout or error. Never blend.
  - Test Used asks with New-only sold, one New sale at $119 beside seven asks, and zero, one, two and three post-trim comps.

- [x] **8. Lock Swift decoding and local math before enabling richer uploads.** In `Market.swift` decode optional `identity_confirmed` and require true plus a direct level and title in both `App.swift` result branches, local estimates, condition changes, history and drafts. Fail closed on absent flag. Deploy server first.
  - Feed only the selected summary into local recalculation.
  - Assert typing, Siri price and edits issue no extra lookups for an existing result. Candidates never unlock estimates. Label “Sold data by SoldComps.io” separately from “Active eBay asking prices”.
  - Mirror `pricing_engine.price_summary` after outlier removal. Net = median × (1 − fee fraction) − fixed − shipping − reserve. Profit = net − purchase. Max buy = max(0, min(net / (1 + ROI), net − goal)). YES requires positive profit ≥ max(goal, purchase × ROI). Compare before cent rounding, display half-up.
  - At median $100, fee 15%, fixed $0.40, shipping $8, reserve $5, ROI 0 and goal $20, expect max $51.60, YES at $51.60 with $20 profit and NO at $51.61. Test zero clamp and pending → price → cleared.
  - [ ] Run the new `Tests/main.swift` boundary assertions through an iOS-capable test harness. The current standalone macOS Swift command cannot import UIKit.

- [ ] **9. Separate Vision input from upload.** Implemented upright normalization, a local frame up to 2048 px, barcode detection before masking, confident upright OCR early exit, quarter-turn retries, ordered lines with confidence/region and spatial grouping, and detached Vision work in `App.swift`.
  - [ ] Rank foreground boxes containing frame center first, then by area. Keep the original available for recovery. Assert rotated and mirrored fixtures map to the same object, clean inputs skip retries, and a larger off-center package cannot donate text.

- [ ] **10. Recover small labels and encode once.** Implemented densest OCR block selection, 15% padding, enlargement up to 2×/2048 px, OCR retry at 0.004, a five-pass/600 ms scheduling cap, a distinct retry crop, 20-line wire cap, and 640 px/160 KB JPEG reduction in `App.swift` and `Market.swift`.
  - [ ] Add baseline-angle deskew, cancel stale scans, and assert tiny, angled, upside-down and cut-off labels, empty masks, byte limits and cancellation with injected Vision results.

- [ ] **11. Replay and release.** Backend gate now passes 68 tests, Node suite previously passed 47 tests, and the current iOS Simulator target builds. The signed Debug app previously installed and launched on iPhone 17 Pro Max. `Tests/FastEstimateMain.swift` now runs without UIKit; the broader `Tests/main.swift` still needs an iOS-capable harness. Device replay of gate/caching behavior remains open.
  - [x] Run the backend and Node gates and build for Simulator, generic iPhone, and the connected iPhone.
  - [ ] Replay U01 readable, U02 hidden, U03 clutter, R12/R28 uncertain variants and unrelated fragrance photos through the new Vision path. Record local Vision, request and end-to-end p50/p95 plus provider counts over 20 cold and warm runs. Verify manual, camera, library and mock DAT paths. The local macOS Vision harness returned `VNError.nilError` for a fixture and generated JPEG, so it cannot substitute for device replay.

## P0: Paid SoldComps cost gate

This plan changes the native FastAPI v1 valuation flow only. Keep the existing 14/20 visual consensus and require exact keyword corroboration for visual identity. The implementation keeps all 54 prior backend tests green; the suite now has 68 tests. Active asks remain visibly separate from SoldComps sales and conditions never mix. No API key enters response data, logs, fixtures, or iOS code.

### Original pipeline findings

- Before this plan, `create_scan_router` called SoldComps after identity confirmation without first checking whether active asks could rule out the entered buy price.
- Before this plan, `CachedSoldComps` used a two-day normalized-query key without GTIN/variant identity or freshness/source metadata.
- Before this plan, the native response lacked cache age, gate details, lookup outcome and valuation provenance.

### Locked Stage 1 behavior

1. After identity confirmation, normalize/dedupe eBay fixed-price US rows and apply strict identity, variant, junk/accessory and selected-condition filters. A listing is gate-eligible only when its ID came from the winning verified GTIN/exact-identity branch, or an independent verifier confirms every identity discriminator in that listing. Do not reuse the permissive roughly-half-token comparable check as gate eligibility. Require an explicit accepted `conditionId`/condition mapping; `Unknown` never matches Used. Match material variants and quantity (including fragrance volume/concentration, tester/partial/sampler). Apply the same strict checks to sold rows.
2. For each row, calculate delivered ask cents as item price plus minimum known USD `shippingOptions[].shippingCost.value`. Zero is valid free shipping. A row with missing, malformed, or non-USD shipping remains visible in `listings` but does not count toward a decisive gate sample. Keep USD integer cents internally.
3. Compute the outlier-trimmed active floor, p25, median and p75 from at least five eligible rows. Make the active-to-sold factor configurable as `COPILOT_ACTIVE_TO_SOLD_FACTOR`, default `0.80`. Use `median × factor` only for the provisional active fallback estimate. This is a deliberately conservative planning assumption and must be calibrated from this service’s later sold results.
4. Treat p75 as a diagnostic, not as the hard upper bound: a percentile can discard a legitimate higher-priced tail. For a decisive gate, require at least five eligible exact-condition rows, at least three distinct sellers, and at least five rows after existing outlier trim. Compute a conservative ceiling as `raw_max_delivered + max($10, 20% * raw_max_delivered)`, rounded up to cents. Use `net = ceiling*(1-fee)-fixed-outbound_shipping-reserve`, `profit = net-(purchase_price ?? 0)`, and required profit `max(goal, purchase_price*ROI)` (or `goal` when purchase is null). Skip only when profit is non-positive or below required profit, comparing before rounding; equality to a positive threshold passes. With no purchase price, skip only when the optimistic ceiling cannot yield the goal even at zero purchase. Do not issue a YES/NO when `purchase_price` is null. A skip with a price returns provisional low-confidence `NO`; without a price it returns null verdict and `Too Low Margin` status. Before enabling the gate, shadow it against representative historical SoldComps fixtures and assert no sold fixture whose net proceeds can meet the configured goal is skipped.
5. If the sample has fewer than five eligible rows, mark the gate `insufficient_active_data`. Do not conclude `Too Low Margin` from sparse asks. Treat this as Stage 1 not proving a skip, so a confirmed identity may proceed to cache/provider lookup. This preserves sold-data accuracy for scarce items. For a Stage 1 pass, use SoldComps only after cache lookup misses.

Stage 1 statuses are `not_run` for unconfirmed identity, `skip_low_margin`, `eligible`, and `insufficient_active_data`. Do not run it on broad categories, uncorroborated visual matches, or unresolved variants. A selected-condition sold cache hit takes precedence at zero marginal paid cost, including when the gate would otherwise skip. Confidence-decayed stale hits remain usable through day 14 without refreshing; after that they are misses. Sparse active evidence is indeterminate, not a margin failure, and proceeds to the cache/provider path. When `COPILOT_SOLD_COMPS_API_KEY` is not configured, bypass this new gate and preserve current active-only pricing math and confidence; reserve the 0.80 haircut and forced low confidence for an active estimate after a configured sold lookup or an active gate skip.

### Cache identity and storage contract

Use a provider-independent normalized product identity with a schema-versioned key. Exact validated GTIN wins only when winning identity evidence is the verified GTIN branch: validate ASCII digits/check digit and normalize to GTIN-14 by left-padding; never promote an unmatched raw barcode. Otherwise serialize normalized `brand`, `model`, and explicitly confirmed material `key_variant` (generation, capacity, connector, volume, or size), falling back to the entire verified canonical query when structured fields are unavailable. Specify canonical UTF-8 JSON field order/separators before SHA-256. Unicode NFKD fold, lowercase, trim, collapse whitespace, normalize punctuation, preserve alphanumeric model codes and variant values; revalidate variant on reads to prevent collisions such as 50 ml versus 100 ml.

```text
sold-cache:v2:EBAY_US:gtin:<digits>
sold-cache:v2:EBAY_US:name:<sha256(canonical_identity_json)>
```

The cached value is one all-condition provider response, not one copy per selected condition.

```text
SoldCompsSnapshot {
  schema_version: 2,
  provider: "soldcomps.io",
  marketplace: "EBAY_US",
  currency: "USD",
  identity_key: string,
  canonical_query: string,
  fetched_at: RFC3339 UTC,
  fresh_until: RFC3339 UTC,
  stale_until: RFC3339 UTC,
  items: [{title: string, price_cents: positive integer, condition: string|null,
           url: string|null, sold_at: RFC3339|null, sale_id: string|null}]
}
```

Set v2 physical storage expiry to 14 days (legacy cache entries keep existing TTL). Fresh is `[0,7d)`; serve stale `[7d,14d)` with `low_confidence=true` and `confidence_reason="stale_sold_cache"`; age `>=14d` is a miss. Do not refresh stale hits in this MVP, so paid calls happen only on cache misses. Coalesce concurrent cold misses per key with process-local shared tasks. Multi-worker deployments sharing Redis can still duplicate a simultaneous cold miss; use one worker or add a shared Redis single-flight lock before scaling workers. Cache explicit empty responses for at most 24h and nonempty batches for up to 14d physical expiry. Never extend an old snapshot after failure. Missing/non-list `items` is malformed; only explicit `items: []` is a valid negative. Return cache age seconds when source is `sold_cache`.

### Sold provider and fallback contract

Keep the provider behind a protocol in `backend/app/services/comps.py`:

```text
SoldCompsProvider.search(identity: SoldIdentity, *, market="EBAY_US", limit=20)
  -> SoldCompsBatch(items: CompItem[], provider="soldcomps.io", fetched_at: datetime)
```

`SoldIdentity` carries optional validated GTIN plus canonical query and normalized brand/model/key_variant. Provider exceptions are typed as rate-limited (with optional retry-after), timeout/unavailable, and invalid-response. The HTTP adapter owns authentication and request formatting. Never place provider credentials in `SoldIdentity`, exceptions, logs, or API results. Provider output is validated, deduplicated by stable sale ID (or stable URL plus sold timestamp), capped at 20, USD-only, positive-price-only, and filtered for flagged/unknown-offer rows before snapshot caching. Do not collapse distinct sales because prices match. Missing/non-list envelope is invalid; only explicit empty list means no-match. Enforce one paid attempt per scan and provider-wide 429 cooldown honoring Retry-After (60s default).

For each condition, use condition-matched sold rows when present. One or two sold rows stay provisional and low-confidence per existing behavior. If sold rows are absent for the selected condition, use the independently filtered active asks. On rate limit, timeout, unavailable provider or malformed result, serve a fresh/stale cache if available; otherwise return `valuation_source="active_fallback"`, `pricing_basis="active_asking"`, the configured active haircut and a machine-readable reason. Provider failures force low confidence. For a valid explicit no-match with at least three active comps, preserve the previous confidence bit to keep the existing 54-test contract; the source and sale haircut still identify it as an active fallback. Never average sold rows and active asks together. If identity is unconfirmed, do not read or call the paid provider.

### Exact response schema update

Keep existing fields including numeric `confidence`, `low_confidence`, `pricing_basis`, and `comp_count`. Add these Pydantic types and fields.

```text
ValuationSource = "sold_api" | "sold_cache" | "active_gate_skip" | "active_fallback" | "active_only" | "none"
ActiveGateStatus = "not_run" | "eligible" | "skip_low_margin" | "insufficient_active_data"
ConfidenceReason = "sold_comps" | "provisional_sold" | "active_gate" | "active_fallback" | "active_only" | "stale_sold_cache" | "identity_unconfirmed" | "no_comps"

ActiveGateSummary {
  status: ActiveGateStatus,
  eligible_active_count: integer >= 0,
  active_floor_delivered: number|null,
  active_p25_delivered: number|null,
  active_median_delivered: number|null,
  active_p75_delivered: number|null,
  active_to_sold_factor: number in (0,1],
  conservative_sale_estimate: number|null,
  optimistic_profit_ceiling: number|null,
  reason: "insufficient_active_data" | "optimistic_margin_below_goal" | "active_margin_clears_goal" | "identity_unconfirmed"
}

ScanDecision additions {
  valuation_source: ValuationSource = "none",
  confidence_reason: ConfidenceReason = "no_comps",
  active_gate: ActiveGateSummary|null = null,
  cache_age_seconds: integer >= 0|null = null,
  estimated_sale_price: finite positive USD|null = null,
  sold_lookup_outcome: SoldLookupOutcome = "not_attempted"
}
ConditionOption additions {
  valuation_source: ValuationSource = "none",
  confidence_reason: ConfidenceReason = "no_comps",
  cache_age_seconds: integer >= 0|null = null,
  low_confidence: boolean,
  estimated_sale_price: finite positive USD|null
}
SoldLookupOutcome = "not_attempted" | "cache_hit" | "sold_api_success" | "no_match" | "rate_limited" | "timeout" | "unavailable" | "invalid_response"
```

`valuation_source` is provenance; `pricing_basis` stays the priced data family (`sold` or `active_asking`). Use `sold_cache` for cached hit, `sold_api` for cold success, `active_gate_skip` for early skip, `active_fallback` for active estimate after configured sold lookup failure/no selected-condition matches, `active_only` when SoldComps is unconfigured, and `none` for no estimate. Keep `sold_lookup_outcome` separate to distinguish empty response and typed failures. `estimated_sale_price` is finite positive USD or null and is the exact unrounded basis used for net/profit/max-buy math. Preserve raw ask p25/median/p75 as separate statistics. Existing numeric `confidence` remains identity confidence. Add source, valuation confidence/reason, cache age and estimate to each condition option; selected option and top-level source, stats and estimate must agree. Keep current no-comps/pending semantics. `active_gate` is `not_run` with `identity_unconfirmed` reason when identity is unconfirmed.

### Ordered implementation tasks

Run `cd backend && .venv/bin/python -m pytest -q` after each task. All 54 prior tests, including the original 42 baseline cases, must pass. Add deterministic mock tests before wiring live requests. Do not call live SoldComps from tests. `COPILOT_ACTIVE_GATE_ENABLED` defaults to false until a representative SoldComps-labeled holdout is available and passes the false-negative check.

- [x] **12. Lock response models and source states.** Add provider identity/batch/typed errors and response source, outcome, gate and sale-basis fields. Assert defaults, invalid source rejection, finite sale estimate and selected/top-level source parity. Keep old response fields.
- [x] **13. Implement free active gate.** Added strict exact-token/recognized-condition/known-USD-shipping filters, stable ID and seller minimums, outlier diagnostics, buffered raw maximum and pre-rounding margin/ROI checks. The enabled path has deterministic zero-call, null-price, seller, condition, variant and threshold-boundary tests.
- [x] **14. Implement versioned identity cache.** Added validated GTIN-14 and deterministic normalized identity keying, 14-day physical expiry, 7-day fresh window, stale confidence decay, 24-hour negative caching, process-local per-key single-flight and no refresh of stale hits. Tests cover key equivalence, coalescing and >14-day expiry. Multi-worker Redis single-flight remains a scale-up task.
- [x] **15. Formalize provider adapter and failures.** Added typed timeout/unavailable/429/invalid-response outcomes, explicit-empty versus malformed envelopes, stable sale-ID dedupe, bounded results, a 1.2-second total deadline and Retry-After cooldown. Retained the `.search(str)` compatibility facade. Tests cover 429 cooldown, malformed data, equal-price distinct sales, and safe response/logging.
- [x] **16. Integrate cost gate into `/api/v1/scan`.** Added pre-gate cache reads, one provider lookup on eligible misses, source/outcome/confidence fields and separate active/sold summaries. Kept no-key active-only math. Route tests cover skip=0 paid calls, cache precedence, eligible miss=1 call, failure fallback and pending purchase. Production gate flag remains off pending the holdout.
- [ ] **17. Shadow and measure gate savings/accuracy.** Before enabling early exits, run a labeled sold-positive holdout with buffered gate decisions and report false-negative rate; fail rollout if any sale meeting the target is skipped. Add counters for real paid attempts, cache hits and gate skips without logging raw user inputs or secrets. Deterministic route fixtures now cover low-margin, eligible, cache, failure and call-count behavior. Keep production feature flag off until the real-data holdout exists.
- [x] **18. Preserve iOS/server valuation parity for local price edits.** Decode `estimated_sale_price` and per-condition source/confidence metadata; calculate locally using Decimal from that sale basis and mirror server fee, shipping, reserve and target-profit math. Active ask ranges remain display-only. Gate-skipped results cannot flip to local YES after price edits. Added a Foundation-only parity runner and built the iOS Simulator target. Physical condition-change UX remains part of device replay.

## P0: Beta and App Store launch readiness (audit 2026-12-28)

Decision: ship an iPhone-only Rezilla app through Apple's App Store first, and keep a separate Ray-Ban build for Meta invited testing. Use two Xcode app targets and shared code/schemes in the same repo rather than a long-lived branch, so scan, backend, and valuation fixes stay aligned. The public target must not link the Meta DAT SDK or package wearable entitlements/registration metadata. The wearable target keeps DAT and uses Meta's private release channel for testers. Meta staff stated on Dec 3, 2026 that DAT App Store publishing is unsupported because its iOS SDK currently uses ExternalAccessory and requires MFi authorization/privacy manifests, and corrected its earlier TestFlight guidance. Treat public distribution of the DAT target as blocked until Meta changes its guidance or provides required authorization. [Meta DAT discussion #313](https://github.com/meta/meta-wearables-dat-ios/discussions/313)

Do not add a mandatory subscription wall before beta. SoldComps' current published pricing is 20 credits per search plus one per returned sale: at the existing 20-result cap, a full search costs 40 credits. Its free plan has 2,000 credits/month (about 50 full searches); Starter is $10/month for 75,000 credits. No overage charge is described when monthly and prepaid credits are exhausted; optional auto top-up is off by default. Confirm actual account settings before relying on those limits. For the first controlled beta, set a hard ceiling of 1,600 provider credits/month (40 worst-case full-result requests), retaining 400 credits as a reserve; count reservations atomically before the outbound request, reconcile against provider-reported usage, and never automatically enable top-ups. A client paywall does not protect an unauthenticated backend. First add server-side identity, the hard global usage budget/kill switch, per-user and per-IP rate limits, and paid-attempt accounting. If Rezilla later sells premium scan access, use StoreKit In-App Purchase for in-app digital functionality, make the subscription value ongoing, and add clear price/term/restore disclosures. Apple's current rules require IAP to unlock app functionality and require ongoing value for auto-renewing subscriptions. [SoldComps pricing](https://www.soldcomps.io/pricing), [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/), [Apple subscription setup](https://developer.apple.com/app-store/subscriptions/)

- [x] **19. Fix warm-cache validation and gate verdict consistency before any public or paid beta.** Cached and cold SoldComps rows now pass the same junk, exact identity-token, material-variant and comparable-title filters before pricing. Gate-skip pricing uses only the winning identity branch; with a buy price it forces `NO`, without one it stays pending. Regression coverage verifies an unrelated cached sale is excluded and the selected condition reports the gate-skip source.
- [x] **20a. Add first-stage beta API access controls.** Render generates a distinct API access key; FastAPI checks it on the native scan route. Authenticated scan attempts are limited to 10/minute and 40/day per process. The Render blueprint keeps SoldComps disabled. Tests cover missing/wrong keys and an atomic limit boundary. These counters reset on service restart and are only a small invited-beta guard.
- [ ] **20b. Add durable paid-provider cost controls before enabling SoldComps.** Add a persistent, atomic monthly credit ledger and kill switch; reserve 40 credits per eligible full-result attempt before sending, start at 1,600 credits/month with a 400-credit reserve, and reconcile provider-reported usage without refunding uncertain timeouts. Add paid-attempt/cache-hit/gate-skip metrics without raw input and honor provider cooldown. Map SoldComps 402 to a distinct `quota_exhausted` outcome and explicit active-only fallback. Assert concurrent requests cannot exceed budget and budget zero means zero paid requests. Use a persistent datastore, not process memory, ephemeral disk, or nonpersistent free Redis. Keep `COPILOT_SOLD_COMPS_ENABLED=false` until this task passes.
- [x] **20c. Close hosted legacy routes and the SoldComps kill-switch gap.** When hosted auth is required, expose only `/api/v1/scan` under `/api/*`; return 404 for legacy HTTP and buy-pile routes and deny legacy WebSocket upgrades before acceptance. Legacy `LiveComps` gets no SoldComps adapter unless both the explicit enable flag and provider key are present. Remove the private Node browser path from startup logs. Assertions: health stays public; native scan without/wrong key is 401; buy-pile and legacy HTTP routes are 404 even with a valid key; WebSocket upgrades are refused; active-only legacy comps never call SoldComps.
- [x] **20d. Finish client credential handling and useful hosted errors.** Keychain save/remove reports Security framework failures, the beta key is scoped to the approved HTTPS origin on default/443, scan redirects are refused, malformed responses are handled safely, and 401/429/provider-unavailable statuses get useful messages. An executable Swift harness checks approved and rejected URLs, redirect refusal, error text, and Keychain save/load/replacement/removal. The UI distinguishes SoldComps provider failure from unconfirmed identity and falls back with a low-confidence note when active asks are used. Live hosted wake/retry and fresh-install checks remain in 21b/21c.
- [x] **21a. Deploy the hosted phone scan path.** Render has the Node service and FastAPI service, eBay Browse credentials are wired to FastAPI through the Blueprint, the hosted access key is configured in the app, and the user confirmed an iPhone camera scan works. Hosted SoldComps remains off.
- [ ] **21b. Roll out and verify the hardened API build.** Local changes from 20c/20d are not deployed. Live check on 2026-12-28: `/health` returns 200 but omits the new `ebay_configured` field, `/ready` returns 404, and an empty unauthenticated native scan returns 401. Deploy route restrictions and key changes; then verify `/health`, `/ready` (503 without eBay or required auth configuration), authorized native scans, legacy/buy-pile 404s, refused WebSocket upgrades, cold-start recovery, and active-only result labels from a fresh iPhone install. Do not enable SoldComps before 20b.
- [ ] **21c. Add public-app API access without a shared client secret.** The App Store iPhone Release target now fixes the API host, hides the pasted beta-key UI, and keeps defect descriptions local while applying local reserve rules; Debug and wearable beta builds retain operator configuration and optional server assessment. Add server-issued per-install/user credentials and revocation, durable per-user and global quotas, abuse controls, and privacy-safe accounting. Quotas and revocation must live in a persistent datastore and survive API process restarts; Render free Key Value is in-memory only and does not satisfy this requirement. Keep the hosted route allowlist strict regardless of auth mode. Assert copied/revoked credentials, parallel requests, quota exhaustion, restart behavior, no raw defect-description upload from phone Release, and that public Release requests can only reach the approved Rezilla API host; keep eBay credentials backend-only and SoldComps disabled until 20b.
- [x] **22a. Add separate phone and wearable Xcode targets.** `RezillaPhone` uses the existing public bundle ID, phone camera/photo picker, and shared market/estimate sources; it does not compile `Glasses.swift`, link MWDAT products, or bundle mock media. `Rezilla` remains the wearable target with `.wearables` bundle ID, MWDAT products, mock resources, and explicit `REZILLA_WEARABLES` compilation condition. Both Debug Simulator schemes and both Release builds pass. The phone app bundle has no embedded frameworks, MWDAT symbols, mock assets, or wearable Info.plist keys. Installed and launched the phone build on the connected iPhone 17 Pro Max. The public Release target fixes the API host and hides invited-beta key controls, but Task 21c must provide safe public backend access before App Store submission.
- [ ] **22b. Finish release-target validation and signing.** Verify Apple and Meta bundle IDs in their portals before upload; Apple locks a bundle ID after first upload. Add target-specific app icons, privacy manifests and signing settings. Assert both Release schemes archive; inspect the public archive's linked frameworks, resources, Info.plist, and signed entitlements for zero DAT/accessory contents; verify both variants install side by side if their identifiers permit.
- [ ] **23. Release the iPhone-only version on Apple's App Store.** Configure its App Store Connect record, bundle ID/signing, privacy policy and support URLs, camera/photo/OCR and eBay privacy disclosures, screenshots, age rating, description, review contact, privacy manifest, and live backend. Use Task 21c's per-install/user server access; never embed or request the operator beta key. Verify clean install, phone scan, permission denial/regrant, hosted cold start, and no verdict for unconfirmed identity. Do not bundle Meta SDKs or wearable credentials. Apple requires privacy details and complete review metadata. [App privacy details](https://developer.apple.com/app-store/app-privacy-details/), [submit an app](https://developer.apple.com/help/app-store-connect/manage-submissions-to-app-review/submit-an-app/), [complete review information](https://developer.apple.com/help/app-review/before-submitting-for-review/complete-review/)
- [ ] **24. Prepare the separate Ray-Ban version for Meta invited testing.** Configure the wearable target with the Meta Developer Center App ID/client token, app link/universal-link callback and supported entitlements. Publish/assign an integration version to a private Meta release channel and invite tester Meta accounts. Install the iOS wearable build through the currently supported developer/test distribution method separately from Meta channel authorization. Validate signed install, pairing, permissions, capture, hosted scan, disconnect/recovery, and cold/warm service behavior on real supported glasses. Keep the channel invite-only; it is not an app store and does not automatically publish the iOS binary.
- [ ] **25. Run a controlled wearable beta before deciding on a paywall.** Invite a small group through Meta's release channel and test the full glasses-to-verdict flow. Instrument scans, cache hits, paid attempts, provider quota remaining and support reports. Measure cost per successful valuation, recognition/false-no verdict rate, retention and willingness to pay. Then choose a free allowance plus optional subscription only if measured variable cost and user value justify it. For any future IAP, validate entitlements on the server, support restore, and show subscription price/term/value before purchase.

## Product roadmap

### P0: Reliable item recognition

- [x] Return normalized product type, brand, model, and accessory/product state; omit unsupported identity details rather than guessing them.
- [x] Reject duplicate/unverified numeric model claims and nearby text attribution; U03 shaker-with-clutter is a no-guess regression.
- [x] Leave numeric shoe/tool variants uncertain when the photo does not show a readable model label; R12 and R28 check this behavior.
- [ ] Ask for another angle or a readable label when the image cannot distinguish close models; do not silently price a broad category such as “headsets” as the exact item.
- [ ] Match the visual result against marketplace listing titles and item specifics. Exclude listings for cases, chargers, parts, bundles, and incompatible generations unless the scanned item is one of those.
- [x] Add a confidence gate that blocks estimates for broad categories and unresolved identity choices; broaden it to explicit ranked alternatives for medium confidence.
- [x] Build the current 45-case, 18-category regression set with AirPods, electronics, shoes, collectibles, clutter, and user photos; grow real-world coverage as new failure cases appear.

### P0: Defensible valuation and buy decision

- [x] Keep sold prices separate from active asking prices; label each estimate and allow manual sold-price input in the browser.
- [x] Filter comps by exact identity/variant, condition, US location, and reject accessories, parts-only listings, bundles, and statistical outliers.
- [x] Match comps to the seller-selected Used, New, Open box, or Refurbished condition.
- [x] Show comp count, active asking price source, typical price range, and a robust median; manual sold prices are labeled separately and described as recent.
- [x] Calculate expected resale proceeds after fees, shipping, defect reserve, and user-entered costs; require the user's purchase price for a verdict.
- [x] Use the configurable minimum dollar-profit goal consistently in the iPhone and FastAPI paths; keep weak identity/comps visibly marked low confidence.
- [x] Add and run repeatable tests for exact-match filtering, fee math, defect reserves, low-comp cases, and the buy/no-buy threshold.

### P1: Draft and post listings

- [x] Add “Create listing draft” after a confirmed scan. Generate an editable title, description, condition note, and suggested asking price from the identity and defect notes.
- [ ] Let the seller review and edit every field before posting. Publishing must be a deliberate final action; never auto-post after a scan.
- [ ] Add eBay category, item specifics, and photo handling to the review draft.
- [ ] Start with eBay only. Connect each seller's own eBay account using OAuth; keep seller tokens on the backend and never ship shared credentials in the app.
- [ ] Implement eBay's Inventory API flow: create/replace the inventory item, create an offer, then publish the offer. Set up the seller's inventory location and required payment, fulfillment, and return policies, and surface API validation errors in the draft.
- [ ] Support saving a draft when the seller has not finished account setup. Add other marketplaces only after the eBay flow is stable.
- [ ] Verify draft creation and publishing in eBay's supported test environment, then validate production authorization and listing behavior with a seller account.

## Known MVP limits

- Product recognition uses Apple Vision preprocessing and eBay visual/keyword matches; ambiguous identity stays unconfirmed. Defect reserves use deterministic rules without a model.
- Native FastAPI scans prefer condition-matched SoldComps.io sales when configured and fall back to active eBay asking prices. The browser route still uses active asks unless the user enters recent sold prices manually.
- eBay's Marketplace Insights sold-data API is restricted and not open to new developers; SoldComps.io is the current third-party sold-data adapter and its terms require attribution.
- Listing drafts are editable and can be copied/shared into eBay, but Rezilla cannot publish them yet. Direct publishing needs an eBay seller OAuth RuName, seller-level authorization, required business policies, and inventory location. The current `.env` has only Browse app credentials; those do not authorize seller listings.
- Product match and condition estimates need real-device testing before being treated as reliable.
