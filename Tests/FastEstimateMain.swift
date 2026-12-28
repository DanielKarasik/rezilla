import Foundation

@main
struct FastEstimateChecks {
static func main() {
let boundaryYes = FastEstimate(salePrice: 100, buyCents: 5_160, feeCents: 1_500,
                               shippingCents: 800, conditionReserveCents: 500,
                               targetProfitCents: 2_000, targetROI: 0)!
let boundaryNo = FastEstimate(salePrice: 100, buyCents: 5_161, feeCents: 1_500,
                              shippingCents: 800, conditionReserveCents: 500,
                              targetProfitCents: 2_000, targetROI: 0)!
precondition(boundaryYes.maxBuy == 51.6 && boundaryYes.profit == 20 && boundaryYes.verdict == "YES")
precondition(boundaryNo.verdict == "NO")

let staleOrGateSkipped = FastEstimate(salePrice: 100, buyCents: 2_000, feeCents: 1_500,
                                       shippingCents: 800, conditionReserveCents: 500,
                                       targetProfitCents: 2_000, targetROI: 0, gateSkipped: true)!
precondition(staleOrGateSkipped.verdict == "NO")

let pending = FastEstimate(salePrice: 100, buyCents: nil, feeCents: 1_500,
                           shippingCents: 800, conditionReserveCents: 500,
                           targetProfitCents: 2_000, targetROI: 0)!
precondition(pending.verdict == nil && pending.profit == nil && pending.maxBuy == 51.6)

let activeEstimate = FastEstimate(salePrice: 80, buyCents: 2_000, feeCents: 1_500,
                                  shippingCents: 800, conditionReserveCents: 500,
                                  targetProfitCents: 2_000, targetROI: 0)!
precondition(activeEstimate.profit == 34.6 && activeEstimate.verdict == "YES")

print("FastAPI estimate parity checks passed")
}
}
