from decimal import Decimal

from app.services.active_gate import evaluate_active_gate


def _rows(prices=(100, 101, 102, 103, 104), sellers=('a', 'b', 'c', 'a', 'b')):
    return [
        {'itemId': f'id-{index}', 'title': 'Acme Radio 100 ml', 'condition': 'Used',
         'price': {'value': str(price), 'currency': 'USD'},
         'shippingOptions': [{'shippingCost': {'value': '0', 'currency': 'USD'}}],
         'seller': {'username': seller}}
        for index, (price, seller) in enumerate(zip(prices, sellers))
    ]


def _gate(rows, purchase=Decimal('500')):
    return evaluate_active_gate(
        rows, identity='Acme Radio 100 ml', condition='used', purchase_price=purchase,
        fee_pct=Decimal('.13'), fixed_fee=Decimal('.40'), outbound_shipping=Decimal('8'),
        reserve=Decimal('0'), target_roi=Decimal('.5'), target_profit=Decimal('20'))


def test_active_gate_requires_five_rows_three_sellers_and_post_trim_five():
    summary, skip = _gate(_rows()[:4])
    assert summary.status == 'insufficient_active_data'
    assert not skip
    summary, skip = _gate(_rows(sellers=('a', 'a', 'a', 'b', 'b')))
    assert summary.status == 'insufficient_active_data'
    assert not skip
    summary, skip = _gate(_rows(prices=(100, 101, 102, 103, 10000)))
    assert summary.status == 'insufficient_active_data'
    assert not skip


def test_active_gate_counts_free_shipping_and_uses_untrimmed_buffered_max():
    rows = _rows(prices=(100, 120, 130, 140, 150))
    summary, skip = _gate(rows)
    assert summary.status == 'skip_low_margin'
    assert skip
    assert summary.active_median_delivered is not None
    assert summary.conservative_sale_estimate == 180


def test_active_gate_rejects_unknown_shipping_condition_identity_and_variant():
    rows = _rows()
    rows[0]['condition'] = 'Unknown'
    rows[1]['shippingOptions'] = [{'shippingCost': {'value': '5', 'currency': 'CAD'}}]
    rows[2]['title'] = 'Acme Radio 50 ml'
    summary, skip = _gate(rows)
    assert summary.eligible_active_count == 2
    assert summary.status == 'insufficient_active_data'
    assert not skip


def test_active_gate_does_not_skip_when_optimistic_margin_meets_threshold():
    summary, skip = _gate(_rows(), purchase=Decimal('10'))
    assert summary.status == 'eligible'
    assert not skip


def test_active_gate_threshold_equality_is_eligible_before_rounding():
    rows = _rows(prices=(100, 100, 100, 100, 100))
    summary, skip = evaluate_active_gate(
        rows, identity='Acme Radio 100 ml', condition='used', purchase_price=Decimal('100'),
        fee_pct=Decimal('0'), fixed_fee=Decimal('0'), outbound_shipping=Decimal('0'),
        reserve=Decimal('0'), target_roi=Decimal('0'), target_profit=Decimal('20'))
    assert summary.conservative_sale_estimate == 120
    assert summary.optimistic_profit_ceiling == 20
    assert summary.status == 'eligible'
    assert not skip
