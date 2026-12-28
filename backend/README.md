# Rezilla v1 API

FastAPI scan service with deterministic pricing, eBay Browse searches and a no-op v2 vision extension.

## Run

```sh
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
USE_MOCK_EBAY=true uvicorn app.main:app --host 127.0.0.1 --port 8790
```

Set `EBAY_APP_ID` and `EBAY_CERT_ID` for live eBay Browse searches. Missing credentials return HTTP 503. The mock provider is used by unit tests only. The legacy scan remains available at `/api/v1/scan/legacy`.

## Scan API

`POST /api/v1/scan` accepts JSON or multipart JPEG plus metadata. The JPEG must be at most 640px and 160KB. JSON fields include `image_base64`, `barcodes`, tagged `ocr`, `visual_labels`, `condition`, `condition_reserve`, `purchase_price`, `platform_fee_pct`, `fixed_fee`, `est_shipping`, `target_roi_pct`, and `target_profit_usd`. `condition_reserve` is a USD amount computed from defect notes on the client and deducted from estimated profit and max-buy math.

```json
{
  "barcodes": ["012345678905"],
  "ocr": [{"text":"J97","type":"model","confidence":0.96}],
  "condition":"used",
  "condition_reserve":5.00,
  "purchase_price":10,
  "platform_fee_pct":0.1325,
  "fixed_fee":0.4,
  "est_shipping":8,
  "target_roi_pct":0.5,
  "target_profit_usd":20
}
```

The response reports `YES` or `NO` only when `purchase_price` is supplied and eligible comps exist. With comps but no buy price, `verdict` is null and the app prompts for the buy price. With no matching comps, `verdict` is also null and `comp_count` is zero; this is not a `NO` decision. `target_profit_usd` sets the app's minimum dollar-profit goal; `target_roi_pct` can impose an additional ROI floor. The max-buy price satisfies both constraints after fees, shipping, and the defect reserve. eBay listings are filtered to the requested condition, and listings without condition metadata are excluded. v1 uses active asking prices because Browse does not provide sold history. A low sample calls `NoOpVisionFallback`, returns no extra identity, and sets `low_confidence`.

## Architecture

```mermaid
sequenceDiagram
    participant G as Ray-Ban
    participant I as iPhone
    participant B as FastAPI
    participant E as eBay Browse
    participant F as NoOp vision fallback
    G->>I: Capture one frame through Meta DAT
    I->>I: Apple Vision crop, barcode and OCR
    I->>B: POST /api/v1/scan
    par On cache miss
        B->>E: GTIN or model keyword search
        B->>E: Image search
    end
    E-->>B: Active listings
    B->>B: Deduplicate, filter and price
    opt Fewer than 3 results or confidence below 0.65
        B->>F: identify(image, ocr_text)
        F-->>B: None, low confidence
    end
    B-->>I: Verdict, prices and max buy
    I->>G: Local AVSpeechSynthesizer via Bluetooth
```

## Pricing and latency

Pricing uses `Decimal`, interpolated 25th, 50th and 75th percentiles, and 1.5× IQR outlier filtering with five or more results. Maximum buy is `max(0, (median × (1 − fee) − fixed fee − shipping − condition reserve) / (1 + target ROI))`.

The 600ms end-to-end target is not guaranteed. eBay network latency can exceed it. Measure p50 and p95 separately for warm and cold requests. The v1 scan path does not call an LLM.

## Tests

```sh
cd backend
.venv/bin/python -m pytest tests -q
```
