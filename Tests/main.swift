import Foundation
func evaluate(_ cost: String, _ prices: [Int] = [10000, 9800, 40000]) -> Estimate? {
    Estimate(prices: prices, cost: cost, extras: "8", percent: "15", target: "20")
}
let deal = evaluate("30")!
precondition(deal.median == 10000 && deal.sale == 9000 && deal.fee == 1350)
precondition(deal.ceiling == 4850 && deal.net == 3850)
precondition(evaluate("48.50")?.verdict == "Pick up")
precondition(evaluate("48.51")?.verdict == "Pass")
precondition(evaluate("99")!.net < 0)
let pendingFast = FastEstimate(salePrice: 100, buyCents: nil, feeCents: 1500,
                               shippingCents: 800, conditionReserveCents: 500)!
precondition(pendingFast.verdict == nil && pendingFast.profit == nil && pendingFast.maxBuy == 47.73)
let yesFast = FastEstimate(salePrice: 100, buyCents: 4500, feeCents: 1500,
                           shippingCents: 800, conditionReserveCents: 500)!
precondition(yesFast.verdict == "YES" && yesFast.profit == 26.6)
let noFast = FastEstimate(salePrice: 100, buyCents: 6000, feeCents: 1500,
                          shippingCents: 800, conditionReserveCents: 500)!
precondition(noFast.verdict == "NO" && noFast.profit == 11.6)
let goalYes = FastEstimate(salePrice: 100, buyCents: 4500, feeCents: 1500,
                           shippingCents: 800, conditionReserveCents: 500,
                           targetProfitCents: 2000, targetROI: 0)!
let goalNo = FastEstimate(salePrice: 100, buyCents: 5700, feeCents: 1500,
                          shippingCents: 800, conditionReserveCents: 500,
                          targetProfitCents: 2000, targetROI: 0)!
precondition(goalYes.maxBuy == 51.6 && goalYes.verdict == "YES")
precondition(goalNo.verdict == "NO")
let boundaryYes = FastEstimate(salePrice: 100, buyCents: 5160, feeCents: 1500,
                               shippingCents: 800, conditionReserveCents: 500,
                               targetProfitCents: 2000, targetROI: 0)!
let boundaryNo = FastEstimate(salePrice: 100, buyCents: 5161, feeCents: 1500,
                              shippingCents: 800, conditionReserveCents: 500,
                              targetProfitCents: 2000, targetROI: 0)!
precondition(boundaryYes.maxBuy == 51.6 && boundaryYes.profit == 20 && boundaryYes.verdict == "YES")
precondition(boundaryNo.verdict == "NO")
let gateSkippedDeal = FastEstimate(salePrice: 100, buyCents: 2000, feeCents: 1500,
                                   shippingCents: 800, conditionReserveCents: 500,
                                   targetProfitCents: 2000, targetROI: 0, gateSkipped: true)!
precondition(gateSkippedDeal.verdict == "NO")
let activeHaircut = FastEstimate(salePrice: 80, buyCents: 2000, feeCents: 1500,
                                 shippingCents: 800, conditionReserveCents: 500,
                                 targetProfitCents: 2000, targetROI: 0)!
precondition(activeHaircut.profit == 34.6 && activeHaircut.verdict == "YES")
precondition(evaluate("0", [500,300,400,200])?.median == 350)
precondition(evaluate("1", [1,2])?.median == 1)
let withOutlier = Estimate(prices: [10_000, 10_100, 10_200, 10_300, 10_400, 1_000_000],
                           cost: "20", extras: "8", percent: "15", target: "20")!
precondition(withOutlier.median == 10_200 && withOutlier.compCount == 5)
precondition(withOutlier.p25 == 10_100 && withOutlier.p75 == 10_300)
precondition(Market.titleMatches([
    Listing(id: "1", title: "The Spotify Play: How Spotify Built a Music Empire", condition: "Used", price: 2500, link: nil, thumbnail: nil),
    Listing(id: "2", title: "Spotify Play book hardcover", condition: "Used", price: 1800, link: nil, thumbnail: nil),
    Listing(id: "3", title: "Spotify Play replacement case only", condition: "Used", price: 900, link: nil, thumbnail: nil)
], query: "The Spotify Play").map(\.id) == ["1", "2"])
precondition(parseSoldPrices("85 90 100") == [8500, 9000, 10000])
precondition(parseSoldPrices("$85, $90; $100") == [8500, 9000, 10000])
precondition(parseSoldPrices("1,200 1,300 1,400") == [120000, 130000, 140000])
precondition(parseSoldPrices("85 90") == [])
precondition(parseSoldPrices("85 nope 100") == [])
precondition(parseSoldPrices("   ") == nil)
let soldDeal = Estimate(prices: [], cost: "45", extras: "8", percent: "15", target: "20",
                        soldPrices: [8500, 10000, 12000])!
precondition(soldDeal.median == 10000 && soldDeal.sale == 10000 && soldDeal.basedOnSoldPrices)
precondition(soldDeal.net == 200 && soldDeal.verdict == "Pass")
for invalid in ["", "free", "-1", "1.001", "NaN"] { precondition(evaluate(invalid) == nil) }
let row = #"{"itemId":"a","title":"Example","price":{"value":"20.95","currency":"USD"},"buyingOptions":["FIXED_PRICE"]}"#
let page = ["a","a","b","c"].enumerated().map { index, id in
    row.replacingOccurrences(of: #""a""#, with: "\"\(id)\"")
        .replacingOccurrences(of: "USD", with: index == 2 ? "EUR" : "USD")
        .replacingOccurrences(of: "FIXED_PRICE", with: index == 3 ? "AUCTION" : "FIXED_PRICE")
}
let items = try Market.decode(Data("{\"itemSummaries\":[\(page.joined(separator: ","))]}".utf8))
precondition(items.count == 1 && items[0].price == 2095)
print("Pricing and marketplace checks passed")
let sampleRows = ["Sony WH-1000XM4","Sony WH1000XM4","Sony WH-1000XM4","Sony WH-1000XM3","Sony WH-1000XM4 Replacement pads"].enumerated().map { index, name in
    Listing(id: String(index), title: name, condition: "Used", price: 10000, link: nil, thumbnail: nil)
}
precondition(Market.automaticMatches(sampleRows, query: "") == ["0","1","2"])
precondition(Market.automaticMatches(sampleRows, query: "Sony WH1000XM3").isEmpty)
var cars = sampleRows
cars[0].categories = ["Cars & Trucks"]
precondition(Market.automaticMatches(cars, query: "").isEmpty)
precondition(Market.conditionMatches("Used", target: "Used"))
precondition(Market.conditionMatches("Very Good - Refurbished", target: "Refurbished"))
precondition(!Market.conditionMatches("Very Good - Refurbished", target: "Used"))
precondition(Market.conditionMatches("Open box", target: "Open box"))
precondition(!Market.conditionMatches("New", target: "Used"))
print("Automatic match checks passed")
precondition(ConditionReserve("cracked screen and missing charger").amount == 6500)
precondition(ConditionReserve("not working and scratches").amount == 11000)
precondition(ConditionReserve("normal wear").amount == 0)
precondition(Market.conditionEndpoint("https://rezilla.example/private/")?.absoluteString == "https://rezilla.example/private/condition")
precondition(Market.conditionEndpoint("http://rezilla.example/private/") == nil)
let oldScan = #"{"id":"old","name":"Headphones","buy":4500,"profit":3497,"pickUp":true,"date":0}"#
let migratedScan = try JSONDecoder().decode(SavedScan.self, from: Data(oldScan.utf8))
precondition(migratedScan.defects.isEmpty)
precondition(migratedScan.condition == "Used")
print("Condition reserve checks passed")
