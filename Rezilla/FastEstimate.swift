import Foundation

struct FastEstimate {
    let verdict: String?
    let profit: Double?
    let maxBuy: Double

    init?(salePrice: Double?, buyCents: Int?, feeCents: Int, shippingCents: Int,
          conditionReserveCents: Int, fixedFeeCents: Int = 40,
          targetProfitCents: Int = 0, targetROI: Double = 0.50, gateSkipped: Bool = false) {
        guard let salePrice, salePrice > 0, salePrice.isFinite, (0...10_000).contains(feeCents),
              shippingCents >= 0, conditionReserveCents >= 0, fixedFeeCents >= 0,
              targetProfitCents >= 0, let sale = Decimal(string: String(salePrice)),
              let roi = Decimal(string: String(targetROI)), roi >= 0 else { return nil }
        let fee = Decimal(feeCents) / Decimal(10_000)
        let costs = Decimal(fixedFeeCents + shippingCents + conditionReserveCents) / Decimal(100)
        let net = sale * (Decimal(1) - fee) - costs
        let buy = buyCents.map { Decimal($0) / Decimal(100) }
        let roiCeiling = net / (Decimal(1) + roi)
        let profitCeiling = net - Decimal(targetProfitCents) / Decimal(100)
        let rawMax = max(Decimal(0), min(roiCeiling, profitCeiling))
        maxBuy = Self.roundCents(rawMax)
        guard let buyAmount = buy else {
            verdict = nil
            profit = nil
            return
        }
        let rawProfit = net - buyAmount
        profit = Self.roundCents(rawProfit)
        let required = max(Decimal(targetProfitCents) / Decimal(100), buyAmount * roi)
        verdict = rawProfit > 0 && rawProfit >= required && !gateSkipped ? "YES" : "NO"
    }

    private static func roundCents(_ value: Decimal) -> Double {
        var source = value * Decimal(100)
        var rounded = Decimal()
        NSDecimalRound(&rounded, &source, 0, .plain)
        return (rounded as NSDecimalNumber).doubleValue / 100
    }
}
