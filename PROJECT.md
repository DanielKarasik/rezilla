# Rezilla Project Context

Keep this file current when architecture, product behavior, or release status changes. Read it before making a broad change.

## Product

Rezilla is an iPhone companion for quickly checking whether an item is worth buying for resale. A scan should identify the item, fetch comparable eBay listings, filter to the selected condition, and show a simple buy decision and estimated profit. The app supports manual search and photo scanning; Meta Ray-Ban capture is an optional input path.

## Native recognition audit (2026-12-27)

Scope is the phone-facing FastAPI v1 path. In `Rezilla/Market.swift`, `fastAPIEndpoint` maps ports 8788 and 8790 to 8790. Other server paths, browser Node behavior, legacy scans and v2 WebSocket results are separate. README image-first and 100-listing descriptions do not describe this route.

| Stage today | Consequence |
| --- | --- |
| `Rezilla/App.swift` shares one photo path for camera, library and optional DAT snapshot. `foregroundCrop` picks the largest masked bounding extent, falling back to the original on failure. A 640 px thumbnail feeds barcode, OCR, classification and quality 0.8 JPEG upload. | A hand or adjacent package can win. A cut-off label or barcode cannot be recovered downstream. Small print loses detail before recognition. JPEG quality alone does not guarantee the server's 160,000-byte cap. Debug mock photo selection already resizes to 640. |
| `ocrHints` runs accurate English OCR without correction, minimum height 0.008, up/left/right on the CGImage, confidence ≥0.5. It stops at eight distinct strings and joins them in pass/confidence order. | Quarter turns help vertical text. There is no explicit upside-down pass, oblique deskew, label zoom or reading-order grouping. Early clutter can fill all slots. Barcode and classification use image orientation metadata separately. |
| `Market.scanFast` sends one joined hint at 0.9. A code or ISBN regex tags the whole string as model. | Geometry and true confidence disappear. A stray code can bypass OCR agreement, and a joined hint over 180 characters fails validation. |
| `backend/app/api/scan.py` keeps hints ≥0.55, normalizes repeated/near-duplicate words, chooses just one of first barcode → model/part/ISBN → typed query → OCR, then awaits that job and image together. `services/comps.py` requests 20 US fixed-price results per Browse call. | A failed code prevents a better label query. A fast match waits for the slow branch. Only raw OCR gets title agreement (up to two tokens required, potentially zero). Other nonempty text branches can adopt a noisy first title as the sold query. |
| With no text winner, market or Vision category precedes specific consensus, then title category. Either visual level triggers another serial keyword lookup. | Broad categories can hide stronger evidence. Twenty unrelated hits cannot establish an exact identity. The reported successful “Ramon Monegal Ibiza Sunset Cafe” text search motivates recovering printed words. It does not justify adding missing brand text. |
| Sold lookup excludes visual/category, but the active merge still prices them, including condition options. Swift sets `identityConfirmed` from title presence and recomputes from medians. | Low confidence does not prevent a verdict. A title alone can unlock both server and local pricing. First-hit model/query matches can also spend sold quota prematurely. |
| `backend/app/main.py` configures async httpx timeouts of 1.4 s for Browse and 2.5 s for sold. Swift sets 3.5 s on the request. | Sequential stages can exceed the client timeout. Vision time precedes that request. These are configured limits, not latency measurements. |

## Target behavior (planned, not deployed)

Follow the [ordered native v1 contract](MVP_TASKS.md#native-v1-recognition-contract) for implementation and acceptance tests. Keep the visual consensus function and its approximately 14/20 threshold unchanged. A specific consensus can unlock valuation only when a separate keyword search returns titles containing every consensus term. Broad categories and uncorroborated image hits remain candidates. Ask for a label, another angle or a precise manual search when that evidence is unavailable.

Use one canonical identity across all conditions. Prefer matching SoldComps.io sales and otherwise use matching active eBay asks. Show separate sources, count and attribution. One or two comps permit a provisional low-confidence decision. Zero means **No comps**. Without a typed or spoken purchase price show **Enter buy price** when comps exist. Recalculate locally when price changes. Keep candidate listings browsable without implying a valuation.

## Implementation status (2026-12-27)

- FastAPI now emits `identity_confirmed`. Verified direct GTIN/model/query/OCR evidence can populate pricing summaries. Specific visual consensus can also qualify after a separate keyword search corroborates every consensus term. Broad categories and uncorroborated image hits remain candidates. Duplicate eBay IDs do not add consensus votes. The existing consensus threshold remains unchanged.
- Native v1 accepts a second JPEG and OCR line hints with confidence, region, group and order. OCR query construction ranks label blocks and filters weak/generic text. The request waterfall exits on direct evidence, delays image search by 250 ms when text evidence is pending, limits Browse calls to four, and uses a .9 second per-call ceiling within a 1.8 second discovery budget. SoldComps HTTP timeout is .9 seconds and concurrent cold requests for one normalized query are coalesced.
- iOS normalizes the input image, reads barcodes before foreground masking, uses a 2048 px local frame, sorts OCR lines, groups nearby lines, stops after strong upright evidence, and tries an enlarged padded label crop before rotated OCR. Masking and OCR run in detached tasks. Uploaded JPEGs are reduced until they fit 640 px and 160,000 bytes. The phone sends actual per-line OCR confidence and region metadata.
- Remaining validation: the Vision crop path has only been compiled, not replayed across U01/U02/U03 and rotated fixture photos on an iPhone. The local `Recognize.swift` runner returned `VNError.nilError` on the fixture and a generated JPEG, so it could not serve as a macOS replay harness. Foreground masking still selects the largest instance instead of ranking center-containing boxes. Deskew from text baselines, cancellation of stale Vision work, a Vision-injected unit harness, end-to-end p50/p95 over 20 runs, and signed physical iPhone/Ray-Ban checks remain open.
- Latest known checks before the cost-gate implementation passed 54 backend tests, 47 Node tests, and Xcode Simulator, generic iPhone and signed connected iPhone 17 Pro Max builds. The latest backend suite passes 71 tests. A Foundation-only `FastEstimate` parity runner now executes directly; the broader `Tests/main.swift` still requires iOS because `Market.swift` imports UIKit.
- Native v1 now has a versioned SoldComps cache (validated GTIN-14 or normalized product identity, 7-day fresh/14-day stale, 24-hour negative cache), typed provider failures, one-attempt/429 cooldown handling, and explicit valuation source/outcome fields. Active-gate candidates require stable IDs, exact identity tokens, recognized condition, known USD shipping, five post-trim rows, and at least three sellers. Early exits remain behind `COPILOT_ACTIVE_GATE_ENABLED=false` because this repo has no representative sold-labeled holdout yet; deterministic enabled-path fixtures and call-count tests pass.
- `COPILOT_ACTIVE_TO_SOLD_FACTOR` defaults to `0.80`. Cold-miss single-flight is process-local; multi-worker Redis needs a shared lock before scaling beyond one worker.
- The iOS FastAPI result path decodes the server's `estimated_sale_price` and condition-level provenance. Local edits use decimal arithmetic from that sale assumption while active ask percentiles remain display statistics. A gate-skipped result cannot flip to local YES on a price edit.

## Release assessment (2026-12-28)

Current release plan: ship an iPhone-only target through Apple's App Store first, then keep the Ray-Ban target as a separate Meta invited-test build until public DAT distribution is supported. Sol reviewed this split and recommends separate Xcode targets/schemes in one repo rather than a long-lived branch; shared scan and valuation fixes then stay aligned. The public binary must omit DAT and must use per-install/user backend access instead of the current manually entered beta key. The iPhone camera path already reaches the hosted Render API; real-glasses registration and capture still need Meta credentials and hardware validation. Meta currently says DAT App Store publishing is unsupported and points developers to invited release channels. The Render services use free hosting; SoldComps stays disabled until a durable monthly provider-credit budget exists. Do not add a required subscription before controlled testing. See `MVP_TASKS.md` for ordered fixes and validation assertions.

## Condition and defect handling

- The user-selected listing condition is `used`, `new`, `open box`, or `refurbished`.
- Filter eBay listings to that tier before calculating the range. Missing condition metadata is excluded. Do not treat unknown condition as Used.
- Keep the selected condition as the primary estimate and return per-condition counts and medians. Show a separate Yes/No estimate for each other condition without mixing those comps into the primary verdict.
- The scan request includes `condition_reserve`, in USD. iOS derives this from the user's defect notes: local semantic assessment when available, then a local rule-based reserve fallback. The app must show the reserve so the user can review its impact.
- Deduct reserve alongside marketplace fees, fixed fee, shipping, and other entered costs in estimated profit and maximum buy price. Clamp the final maximum buy price at zero; do not subtract a reserve twice.
- Photos only support visible-condition estimates. They cannot establish hidden damage or functionality.

## Repository map

- `Rezilla/`: SwiftUI iPhone app, scan flow, Meta DAT integration, local condition handling.
- `backend/app/api/scan.py`: live scan endpoint and eBay result filtering.
- `backend/app/services/ebay.py`: eBay Browse provider.
- `backend/app/services/comps.py`: SoldComps.io provider adapter, versioned native-v1 cache, legacy 48-hour cache wrapper, and legacy comps adapters.
- `backend/app/services/recognition.py`: identity, listing, category, and condition matching.
- `backend/app/services/pricing_engine.py`: deterministic percentile, margin, max-buy, and verdict math.
- `backend/tests/test_core.py`: FastAPI and pricing tests.
- `Tests/`: Swift and JavaScript checks plus recognition fixtures/reports.
- `Tests/recognition-cases.json`: labeled recognition fixtures with product category, source, and scene context.
- `Tests/recognition-latest.md`: latest category performance and exact identity/no-guess tracker.
- `README.md`: run and user-facing behavior notes. `MVP_TASKS.md`: release task tracker.

## Commands

Backend tests (run from `backend/`):

```sh
PYTHONPATH=. .venv/bin/python -m pytest tests -q
```

iOS Simulator build (run from repository root):

```sh
xcodebuild -project Rezilla.xcodeproj -scheme Rezilla \
  -destination 'generic/platform=iOS Simulator' \
  -derivedDataPath /tmp/rezilla-derived build CODE_SIGNING_ALLOWED=NO
```

Browser tests: `node --test Tests/*.test.mjs`.

## Current verification

- Backend suite: 74 tests pass, including identity consensus, valuation source separation, paid-call gating, access control, readiness configuration, non-ASCII auth rejection, and concurrent quota behavior.
- Node suite: 48 tests pass. Xcode 27.3 iOS Simulator Debug build passes with the current Swift request changes.
- Swift transport policy and Keychain lifecycle harness passes: approved HTTPS origin/port checks, redirect refusal, hosted error text, and save/load/replace/remove.
- The user confirmed a phone-camera scan reaches the hosted Render API after eBay credentials were wired to the FastAPI service. The hosted health response reports SoldComps unconfigured and active early exits disabled, so hosted valuation currently uses active eBay asks only.
- Local changes now hide hosted legacy/buy-pile routes, gate legacy SoldComps behind the explicit enable flag and key, scope the iOS beta key to the approved HTTPS host, reject redirects, and remove the private Node browser path from startup logs. These changes still need deployment to Render.
- Added a `RezillaPhone` app target/scheme with the existing public bundle ID and no Meta source, linked package products, mock media, or wearable Info.plist keys. Its Debug Simulator and Release iOS builds pass; the built app has no embedded frameworks or MWDAT-linked symbols. `Rezilla` remains the separate `.wearables` target and its Debug and Release builds pass. Installed and launched `RezillaPhone` on the connected iPhone 17 Pro Max. The phone Release build fixes the API host and hides the invited-beta key controls; it is not App Store-ready until Task 21c adds safe public backend access, and the signed archive, icon, privacy manifest, and store metadata are validated.
- Local vision batch: 44/45 product-type cases passed across 18 categories (36 generated clear/difficult views, 4 controls, 1 synthetic cluttered book, 3 user-provided photos, and 1 public-domain fragrance photo). Clear and difficult generated views both passed 18/18; all 9 exact identity/no-guess checks passed. The model now drops numeric variants it cannot verify from printed text and no longer attaches nearby `VITAMIX` text to the shaker. One product-type miss remains: an unlabeled atomizer bottle is called “bottle” instead of fragrance. See `Tests/recognition-latest.md`; category samples are small and results are directional.
- Hidden-label fragrance identity still needs a readable product label or stronger visual evidence; visible `Ibiza Sunset Cafe` text supports OCR-assisted search. Keep the unlabeled bottle as a regression case.

## Product and engineering constraints

- No cloud vision LLM is called in v1. `VisionFallbackProvider` is an interface with a no-op implementation.
- Keep API keys in local/host environment configuration, never in the iOS app or committed files.
- Configure `COPILOT_SOLD_COMPS_API_KEY` and explicitly set `COPILOT_SOLD_COMPS_ENABLED=true` on the FastAPI server to enable sold comps. Keep it disabled until Task 20b adds the durable monthly provider budget. The server sends only the canonical query, caches results, uses the chosen condition, and falls back to active eBay asks when the provider is unavailable or has no sales for that condition.
- eBay Browse results are active asks. Label them as asking prices; SoldComps.io results are historical sales and must be attributed in the app.
- Keep the scan surface compact: verdict, estimated profit, source-labeled median and range, max buy, comp count/confidence, and condition reserve when nonzero. iOS and FastAPI use the same configurable dollar-profit floor.
- Real Ray-Ban device validation needs physical glasses and Meta Developer configuration; simulator/mock-device coverage is not proof of wireless device behavior.
