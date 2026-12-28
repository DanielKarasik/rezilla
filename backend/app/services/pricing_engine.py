from decimal import Decimal, ROUND_HALF_UP
from statistics import median


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def filter_price_outliers(prices: list[Decimal]) -> list[Decimal]:
    values = sorted(Decimal(p) for p in prices if Decimal(p) > 0)
    if len(values) < 5:
        return values
    q1 = _percentile(values, Decimal('0.25'))
    q3 = _percentile(values, Decimal('0.75'))
    spread = q3 - q1
    return [p for p in values if q1 - Decimal('1.5') * spread <= p <= q3 + Decimal('1.5') * spread]


def _percentile(values: list[Decimal], percentile: Decimal) -> Decimal:
    if len(values) == 1:
        return values[0]
    position = percentile * (len(values) - 1)
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    fraction = position - lower
    return values[lower] + (values[upper] - values[lower]) * fraction


def price_summary(prices: list[Decimal], *, fee_pct: Decimal, fixed_fee: Decimal,
                  shipping: Decimal, target_roi: Decimal, purchase_price: Decimal | None,
                  condition_reserve: Decimal = Decimal(0),
                  target_profit: Decimal = Decimal(0),
                  sale_price_factor: Decimal | None = None) -> dict:
    cleaned = filter_price_outliers(prices)
    if not cleaned:
        return {'comp_count': 0, 'p25': None, 'median': None, 'p75': None,
                'max_buy_price': None, 'estimated_profit': None, 'verdict': None}
    raw_p25, raw_med, raw_p75 = (_percentile(cleaned, p) for p in map(Decimal, ('0.25','0.50','0.75')))
    p25, med, p75 = _money(raw_p25), _money(raw_med), _money(raw_p75)
    sale_price = raw_med * sale_price_factor if sale_price_factor is not None else med
    net_at_median = sale_price * (Decimal(1) - fee_pct) - fixed_fee - shipping - condition_reserve
    roi_ceiling = net_at_median / (Decimal(1) + target_roi)
    profit_ceiling = net_at_median - target_profit
    max_buy = max(Decimal(0), min(roi_ceiling, profit_ceiling))
    profit = net_at_median - purchase_price if purchase_price is not None else None
    required_profit = max(target_profit, purchase_price * target_roi) if purchase_price is not None else Decimal(0)
    verdict = 'YES' if profit is not None and profit > 0 and profit >= required_profit else 'NO' if profit is not None else None
    return {'comp_count': len(cleaned), 'p25': p25, 'median': med, 'p75': p75,
            'estimated_sale_price': sale_price,
            'max_buy_price': _money(max_buy), 'estimated_profit': _money(profit) if profit is not None else None,
            'verdict': verdict}
