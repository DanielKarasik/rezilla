from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from app.config import Settings
from app.schemas import CompsResult, HUDCard, Verdict, VisionResult


def money(value: float | Decimal) -> float:
    return float(Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def trimmed_median(prices: list[float]) -> float | None:
    values = sorted(Decimal(str(p)) for p in prices if p > 0)
    if not values:
        return None
    if len(values) >= 10:
        trim = max(1, int(len(values) * 0.10))
        values = values[trim:-trim]
    return money(median(values))


def make_hud(item: VisionResult, comps: CompsResult, purchase_price: float | None, cfg: Settings) -> HUDCard:
    sold = [entry.price for entry in comps.sold]
    med = trimmed_median(sold)
    active_count, sold_count = len(comps.active), len(sold)
    sell_through = 100 * sold_count / max(sold_count + active_count, 1)
    if med is None or sold_count < cfg.minimum_sold_samples:
        return HUDCard(headline=item.canonical_search_query, verdict=Verdict.unavailable,
                       median_sold=med, sell_through_pct=money(sell_through))
    fee = Decimal(str(cfg.platform_fee_pct)) / 100
    max_buy = max(Decimal('0'), Decimal(str(med)) * (1 - fee) - Decimal(str(cfg.shipping_cost)) - Decimal(str(cfg.target_profit)))
    profit = Decimal(str(med)) * (1 - fee) - Decimal(str(cfg.shipping_cost)) - Decimal(str(purchase_price or 0))
    if purchase_price is None:
        verdict = Verdict.pending
        net_profit = None
    else:
        net_profit = money(profit)
        if profit >= Decimal(str(cfg.target_profit)) and sell_through >= 50:
            verdict = Verdict.strong_buy
        elif profit > 0:
            verdict = Verdict.marginal
        else:
            verdict = Verdict.pass_item
    return HUDCard(headline=item.canonical_search_query, verdict=verdict, median_sold=med,
                   sell_through_pct=money(sell_through), max_buy_price=money(max_buy), net_profit=net_profit)


def spoken_text(card: HUDCard) -> str:
    item = card.headline.strip().rstrip('.')
    if item: item += '.'
    prefix = {Verdict.strong_buy: 'Buy.', Verdict.marginal: 'Marginal.', Verdict.pass_item: 'Pass.'}.get(card.verdict, '')
    parts = [prefix, item]
    if card.median_sold is not None:
        parts.append(f"Median ${card.median_sold:g}.")
    if card.sell_through_pct is not None:
        parts.append(f"{card.sell_through_pct:g}% sell-through.")
    if card.max_buy_price is not None:
        parts.append(f"Max buy ${card.max_buy_price:g}.")
    text = ' '.join(part for part in parts if part)
    words = text.split()
    return ' '.join(words[:12])
