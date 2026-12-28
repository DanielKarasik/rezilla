from decimal import Decimal, ROUND_CEILING
import re
from typing import Any

from app.schemas.scan import ActiveGateSummary
from app.services.pricing_engine import filter_price_outliers, _percentile


def _condition_matches(value: str | None, target: str) -> bool:
    condition = ' '.join((value or '').casefold().replace('-', ' ').split())
    target = target.casefold()
    if not condition or condition == 'unknown':
        return False
    if target == 'new':
        return condition == 'new' or condition.startswith('brand new') or condition.startswith('new with')
    if target == 'open box':
        return condition == 'open box' or condition.startswith('open box ')
    if target == 'refurbished':
        return 'refurb' in condition or 'remanufactured' in condition
    if target == 'used':
        known = ('used', 'pre owned', 'preowned', 'very good', 'good', 'acceptable', 'like new')
        return any(condition == item or condition.startswith(item + ' ') for item in known)
    return False


def _delivered_cents(row: dict[str, Any]) -> int | None:
    price = row.get('price') or {}
    if price.get('currency') != 'USD':
        return None
    try:
        item_cents = int((Decimal(str(price.get('value'))) * 100).quantize(Decimal('1')))
    except Exception:
        return None
    if item_cents <= 0:
        return None
    options = row.get('shippingOptions') or row.get('shipping_options') or []
    shipping = []
    for option in options:
        cost = option.get('shippingCost') or option.get('shipping_cost') or {}
        if cost.get('currency') != 'USD':
            continue
        try:
            value = Decimal(str(cost.get('value')))
            if value.is_finite() and value >= 0:
                shipping.append(int((value * 100).quantize(Decimal('1'))))
        except Exception:
            continue
    if not shipping:
        return None
    return item_cents + min(shipping)


def evaluate_active_gate(rows: list[dict[str, Any]], *, identity: str, condition: str,
                         purchase_price: Decimal | None, fee_pct: Decimal,
                         fixed_fee: Decimal, outbound_shipping: Decimal,
                         reserve: Decimal, target_roi: Decimal,
                         target_profit: Decimal, factor: Decimal = Decimal('.80')) -> tuple[ActiveGateSummary, bool]:
    """Evaluate whether trustworthy active asks can safely rule out a buy.

    Callers must supply rows from the winning verified identity branch. This
    helper additionally requires stable listing IDs and exact condition.
    """
    by_id: dict[str, tuple[int, str]] = {}
    identity_tokens = set(re.findall(r'[a-z0-9]+', identity.casefold()))
    identity_variants = set(re.findall(r'\b(?:\d+\s?(?:gb|tb|ml|oz)|\d+(?:st|nd|rd|th)?\s?gen(?:eration)?|usb\s?c|lightning)\b', identity.casefold()))
    for row in rows:
        listing_id = str(row.get('itemId') or row.get('legacyItemId') or '').strip()
        if not listing_id or listing_id in by_id or not _condition_matches(row.get('condition'), condition):
            continue
        if any(term in str(row.get('title', '')).casefold() for term in (
            'box only', 'manual only', 'replacement', 'for parts', 'broken', 'cord only', 'case only', 'bundle'
        )):
            continue
        title = str(row.get('title', '')).casefold()
        title_tokens = set(re.findall(r'[a-z0-9]+', title))
        if not identity_tokens or not identity_tokens.issubset(title_tokens):
            continue
        title_variants = set(re.findall(r'\b(?:\d+\s?(?:gb|tb|ml|oz)|\d+(?:st|nd|rd|th)?\s?gen(?:eration)?|usb\s?c|lightning)\b', title))
        if identity_variants and not identity_variants.issubset(title_variants):
            continue
        delivered = _delivered_cents(row)
        seller = str((row.get('seller') or {}).get('username') or row.get('seller_username') or '').strip().casefold()
        if delivered is None or not seller:
            continue
        by_id[listing_id] = (delivered, seller)

    delivered_cents = [value for value, _ in by_id.values()]
    trimmed = filter_price_outliers([Decimal(value) / 100 for value in delivered_cents])
    count = len(delivered_cents)
    enough = count >= 5 and len({seller for _, seller in by_id.values()}) >= 3 and len(trimmed) >= 5
    floor = min(trimmed) if trimmed else None
    p25 = _percentile(trimmed, Decimal('.25')) if trimmed else None
    median = _percentile(trimmed, Decimal('.50')) if trimmed else None
    p75 = _percentile(trimmed, Decimal('.75')) if trimmed else None
    conservative = None
    profit_ceiling = None
    skip = False
    status = 'insufficient_active_data'
    reason = 'insufficient_active_data'
    if enough:
        maximum = Decimal(max(delivered_cents)) / 100
        conservative = (maximum + max(Decimal(10), maximum * Decimal('.20'))).quantize(Decimal('.01'), rounding=ROUND_CEILING)
        net = conservative * (Decimal(1) - fee_pct) - fixed_fee - outbound_shipping - reserve
        buy = purchase_price or Decimal(0)
        profit_ceiling = net - buy
        required = max(target_profit, buy * target_roi)
        skip = profit_ceiling <= 0 or profit_ceiling < required
        status = 'skip_low_margin' if skip else 'eligible'
        reason = 'optimistic_margin_below_goal' if skip else 'active_margin_clears_goal'
    summary = ActiveGateSummary(
        status=status,
        eligible_active_count=count,
        active_floor_delivered=float(floor) if floor is not None else None,
        active_p25_delivered=float(p25) if p25 is not None else None,
        active_median_delivered=float(median) if median is not None else None,
        active_p75_delivered=float(p75) if p75 is not None else None,
        active_to_sold_factor=float(factor),
        conservative_sale_estimate=float(conservative) if conservative is not None else None,
        optimistic_profit_ceiling=float(profit_ceiling) if profit_ceiling is not None else None,
        reason=reason,
    )
    return summary, skip
