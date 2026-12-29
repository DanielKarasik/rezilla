import Foundation
import UIKit
import CryptoKit
import Security

private final class RezillaRedirectGuard: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        // Scan credentials must never follow an origin change.
        completionHandler(RezillaTransportPolicy.shouldFollowRedirect(from: response.url, to: request.url) ? request : nil)
    }
}

struct Issue: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

func cents(_ input: String) -> Int? {
    let value = input.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: ",", with: ".")
    guard value.range(of: #"^[0-9]{1,7}(\.[0-9]{1,2})?$"#, options: .regularExpression) != nil,
          let amount = Double(value) else { return nil }
    return Int((amount * 100).rounded())
}

func usd(_ amount: Int) -> String {
    (Double(amount) / 100).formatted(.currency(code: "USD").locale(Locale(identifier: "en_US")))
}

func parseSoldPrices(_ input: String) -> [Int]? {
    let text = input.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !text.isEmpty else { return nil }
    let normalized = text.replacingOccurrences(of: #"(?<=\d),(?=\d{3}(?:\D|$))"#, with: "", options: .regularExpression)
    let tokens = normalized.split(whereSeparator: { $0.isWhitespace || $0 == "," || $0 == ";" })
    let values = tokens.compactMap { cents(String($0).replacingOccurrences(of: "$", with: "")) }
    let count = tokens.count
    guard count >= 3, values.count == count, values.allSatisfy({ $0 > 0 }) else { return [] }
    return values
}

struct ConditionReserve {
    let amount: Int
    let labels: [String]

    init(amount: Int, labels: [String]) {
        self.amount = amount
        self.labels = labels
    }

    init(_ description: String) {
        let rules: [(String, Int, String)] = [
            (#"does not turn on|won't turn on|not working|dead|water damage|water damaged|won't work|doesn't work"#, 10_000, "Major fault"),
            (#"cracked|broken screen|screen damage|shattered"#, 5_000, "Cracked or broken"),
            (#"missing charger|no charger|charger missing"#, 1_500, "Missing charger"),
            (#"missing (a )?(part|piece|component)|incomplete|parts missing"#, 2_500, "Missing parts"),
            (#"battery|won't hold charge|short battery"#, 2_500, "Battery issue"),
            (#"scratch|scuffed|cosmetic wear|dent"#, 1_000, "Cosmetic damage")
        ]
        let found = rules.filter { description.range(of: $0.0, options: .regularExpression.union(.caseInsensitive)) != nil }
        amount = min(15_000, found.reduce(0) { $0 + $1.1 })
        labels = found.map(\.2)
    }
}

struct ConditionAssessment: Decodable {
    let reserve: Int
    let summary: String
}

struct SavedScan: Codable, Identifiable {
    let id: String
    let name: String
    let buy: Int
    let profit: Int
    let pickUp: Bool
    let defects: String
    let condition: String
    let soldPrices: [Int]
    let date: Date

    private enum CodingKeys: String, CodingKey { case id, name, buy, profit, pickUp, defects, condition, soldPrices, date }

    init(id: String, name: String, buy: Int, profit: Int, pickUp: Bool, defects: String,
         condition: String, soldPrices: [Int], date: Date) {
        self.id = id
        self.name = name
        self.buy = buy
        self.profit = profit
        self.pickUp = pickUp
        self.defects = defects
        self.condition = condition
        self.soldPrices = soldPrices
        self.date = date
    }

    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        id = try values.decode(String.self, forKey: .id)
        name = try values.decode(String.self, forKey: .name)
        buy = try values.decode(Int.self, forKey: .buy)
        profit = try values.decode(Int.self, forKey: .profit)
        pickUp = try values.decode(Bool.self, forKey: .pickUp)
        defects = try values.decodeIfPresent(String.self, forKey: .defects) ?? ""
        condition = try values.decodeIfPresent(String.self, forKey: .condition) ?? "Used"
        soldPrices = try values.decodeIfPresent([Int].self, forKey: .soldPrices) ?? []
        date = try values.decode(Date.self, forKey: .date)
    }
}

struct Estimate {
    let median, sale, fee, net, ceiling: Int
    let p25, p75, compCount: Int
    let basedOnSoldPrices: Bool
    let verdict: String

    init?(prices: [Int], cost: String, extras: String, percent: String, target: String,
          soldPrices: [Int]? = nil) {
        let marketPrices = soldPrices ?? prices
        guard !marketPrices.isEmpty, let buy = cents(cost), let other = cents(extras),
              marketPrices.allSatisfy({ $0 > 0 }),
              let rate = cents(percent), rate <= 10000, let goal = cents(target) else { return nil }
        let sorted = Self.withoutOutliers(marketPrices.sorted())
        compCount = sorted.count
        p25 = Self.percentile(sorted, 0.25)
        p75 = Self.percentile(sorted, 0.75)
        median = (sorted[(sorted.count - 1)/2] + sorted[sorted.count/2]) / 2
        basedOnSoldPrices = soldPrices != nil
        sale = basedOnSoldPrices ? median : median * 90 / 100
        fee = (sale * rate + 9999) / 10000
        let proceeds = sale - fee - other
        net = proceeds - buy
        ceiling = proceeds - max(1, goal)
        verdict = net > 0 && net >= goal ? "Pick up" : "Pass"
    }

    private static func percentile(_ values: [Int], _ quantile: Double) -> Int {
        guard values.count > 1 else { return values.first ?? 0 }
        let position = quantile * Double(values.count - 1)
        let lower = Int(position)
        let upper = min(lower + 1, values.count - 1)
        return Int((Double(values[lower]) + Double(values[upper] - values[lower]) * (position - Double(lower))).rounded())
    }

    private static func withoutOutliers(_ values: [Int]) -> [Int] {
        guard values.count >= 5 else { return values }
        let q1 = percentile(values, 0.25)
        let q3 = percentile(values, 0.75)
        let spread = q3 - q1
        let low = Double(q1) - 1.5 * Double(spread)
        let high = Double(q3) + 1.5 * Double(spread)
        let kept = values.filter { Double($0) >= low && Double($0) <= high }
        return kept.isEmpty ? values : kept
    }
}

struct Listing: Identifiable {
    let id, title, condition: String
    let price: Int
    let link, thumbnail: URL?
    var categories: [String] = []
}

enum Market {
    private static func detailCrop(_ jpeg: Data) -> Data? {
        guard let image = UIImage(data: jpeg) else { return nil }
        let format = UIGraphicsImageRendererFormat.default()
        format.scale = image.scale
        let normalized = UIGraphicsImageRenderer(size: image.size, format: format).image { _ in
            image.draw(in: CGRect(origin: .zero, size: image.size))
        }
        guard let cgImage = normalized.cgImage else { return nil }
        let width = CGFloat(cgImage.width) * 0.72
        let height = CGFloat(cgImage.height) * 0.84
        let rect = CGRect(x: (CGFloat(cgImage.width) - width) / 2,
                          y: (CGFloat(cgImage.height) - height) / 2,
                          width: width, height: height).integral
        guard let crop = cgImage.cropping(to: rect) else { return nil }
        return UIImage(cgImage: crop).jpegData(compressionQuality: 0.84)
    }

    private struct Page: Decodable {
        struct Row: Decodable {
            struct Price: Decodable { let value, currency: String }
            struct Image: Decodable { let imageUrl: URL? }
            struct Category: Decodable { let categoryName: String? }
            let categories: [Category]?
            let itemId, title: String
            let condition: String?
            let itemWebUrl: URL?
            let price: Price?
            let image: Image?
            let buyingOptions: [String]?
        }
        let itemSummaries: [Row]?
    }

    static func decode(_ data: Data) throws -> [Listing] {
        var seen = Set<String>()
        let rows = try JSONDecoder().decode(Page.self, from: data).itemSummaries ?? []
        return rows.compactMap { row in
            guard let money = row.price, money.currency == "USD",
                  let price = cents(money.value), price > 0,
                  row.buyingOptions?.contains("FIXED_PRICE") == true,
                  seen.insert(row.itemId).inserted else { return nil }
            return Listing(id: row.itemId, title: row.title, condition: row.condition ?? "Unknown",
                           price: price, link: row.itemWebUrl, thumbnail: row.image?.imageUrl,
                           categories: row.categories?.compactMap(\.categoryName) ?? [])
        }
    }

    static func search(photo: Data?, query: String, token: String) async throws -> [Listing] {
        let path = photo == nil ? "search" : "search_by_image"
        var url = URL(string: "https://api.ebay.com/buy/browse/v1/item_summary/" + path)!
        url.append(queryItems: [.init(name: "limit", value: "100"),
                                .init(name: "filter", value: "buyingOptions:{FIXED_PRICE},itemLocationCountry:US")])
        if photo == nil { url.append(queryItems: [.init(name: "q", value: query)]) }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 25)
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        request.setValue("EBAY_US", forHTTPHeaderField: "X-EBAY-C-MARKETPLACE-ID")
        if let photo {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONEncoder().encode(["image": photo.base64EncodedString()])
        }
        let (data, response) = try await URLSession.shared.data(for: request)
        switch (response as? HTTPURLResponse)?.statusCode {
        case 200: return try decode(data)
        case 204: return []
        case 401, 403: throw Issue("Check your eBay production token and Browse API access in Settings.")
        case 429: throw Issue("eBay search limit reached. Try again later.")
        default: throw Issue("eBay could not search. Try a shorter product name or a different photo.")
        }
    }
}

extension Market {
    struct FastOCRHint {
        let text: String
        let type: String
        let confidence: Double
        let region: String
        let group: Int
        let line: Int
        var json: [String:Any] {
            ["text":text,"type":type,"confidence":confidence,"region":region,"group":group,"line":line]
        }
    }

    struct FastScanDecision: Decodable {
        struct ResultListing: Decodable, Identifiable {
            let id, title, condition: String
            let price_cents: Int
            let url, image: String?
            let sold_at: String?
        }
        struct ConditionOption: Decodable {
            let condition: String
            let comp_count: Int
            let p25: Double?
            let median: Double?
            let p75: Double?
            let pricing_basis: String?
            let valuation_source: String?
            let confidence_reason: String?
            let cache_age_seconds: Int?
            let low_confidence: Bool?
            let estimated_sale_price: Double?
        }
        let title: String?
        let verdict: String?
        let identity_level: String
        let identity_confirmed: Bool?
        let condition_reserve: Double
        let pricing_basis: String
        let confidence: Double
        let low_confidence: Bool
        let comp_count: Int
        let p25: Double?
        let median: Double?
        let p75: Double?
        let max_buy_price: Double?
        let estimated_profit: Double?
        let fallback_invoked: Bool
        let elapsed_ms: Int
        let listings: [ResultListing]?
        let sold_listings: [ResultListing]?
        let condition_options: [ConditionOption]?
        let valuation_source: String?
        let confidence_reason: String?
        let active_gate: ActiveGateSummary?
        let cache_age_seconds: Int?
        let estimated_sale_price: Double?
        let sold_lookup_outcome: String?

        struct ActiveGateSummary: Decodable {
            let status: String
            let eligible_active_count: Int
            let conservative_sale_estimate: Double?
            let optimistic_profit_ceiling: Double?
            let reason: String
        }

        var isConfirmed: Bool {
            identity_confirmed == true && title != nil && ["gtin","model","query","ocr"].contains(identity_level)
        }

        var listingRows: [Listing] {
            (listings ?? []).compactMap { row in
                guard row.price_cents > 0 else { return nil }
                return Listing(id: row.id, title: row.title, condition: row.condition,
                               price: row.price_cents, link: row.url.flatMap(URL.init(string:)),
                               thumbnail: row.image.flatMap(URL.init(string:)))
            }
        }
    }
    private struct FastScanEnvelope: Decodable { let scan_id: String; let result: FastScanDecision }

    static func scanFast(photo:Data?,retryPhoto:Data? = nil,searchQuery:String?,ocr:[FastOCRHint],visualLabels:[(String,Double)],gtin:String?,purchaseCents:Int?,condition:String,conditionReserveCents:Int,fees:String,shipping:String,targetProfit:String,endpoint:URL) async throws -> FastScanDecision {
        guard var parts=URLComponents(url:endpoint,resolvingAgainstBaseURL:false) else { throw Issue("Invalid FastAPI address.") }
        parts.path="/api/v1/scan"
        guard let url=parts.url else { throw Issue("Invalid FastAPI address.") }
        let labels=visualLabels.map { ["label":$0.0,"confidence":$0.1] as [String:Any] }
        let payload:[String:Any]=["image_base64":photo?.base64EncodedString() as Any? ?? NSNull(),"retry_image_base64":retryPhoto?.base64EncodedString() as Any? ?? NSNull(),"search_query":searchQuery as Any? ?? NSNull(),"barcodes":gtin.map{[$0]} ?? [],"ocr":ocr.prefix(20).map(\.json),"visual_labels":labels,"condition":condition.lowercased(),"condition_reserve":Double(conditionReserveCents)/100,"purchase_price":purchaseCents.map{Double($0)/100} as Any? ?? NSNull(),"platform_fee_pct":(Double(fees) ?? 15)/100,"fixed_fee":0.4,"est_shipping":Double(shipping) ?? 8,"target_roi_pct":0,"target_profit_usd":Double(cents(targetProfit) ?? 2000)/100]
        var request=URLRequest(url:url,timeoutInterval:endpoint.scheme == "https" ? 90 : 3.5)
        request.httpMethod="POST";request.setValue("application/json",forHTTPHeaderField:"Content-Type")
        if let accessKey=hostedAccessKey(for:endpoint) { request.setValue(accessKey,forHTTPHeaderField:"X-Rezilla-Access-Key") }
        request.httpBody=try JSONSerialization.data(withJSONObject:payload)
        let redirectGuard=RezillaRedirectGuard()
        let session=URLSession(configuration:.ephemeral,delegate:redirectGuard,delegateQueue:nil)
        defer { session.finishTasksAndInvalidate() }
        let (data,response): (Data,URLResponse)
        do { (data,response)=try await session.data(for:request) }
        catch { throw Issue("Could not reach Rezilla. Check your connection and retry the scan.") }
        guard let status=(response as? HTTPURLResponse)?.statusCode else { throw Issue("Rezilla returned an invalid response.") }
        guard status == 200 else {
            #if DEBUG || REZILLA_WEARABLES
            let betaKeyUIAvailable = true
            #else
            let betaKeyUIAvailable = false
            #endif
            throw Issue(RezillaTransportPolicy.scanError(status: status, betaKeyUIAvailable: betaKeyUIAvailable))
        }
        guard let result = try? JSONDecoder().decode(FastScanEnvelope.self, from: data) else {
            throw Issue("Rezilla returned an invalid response. Try again.")
        }
        return result.result
    }

    private enum SHA256 {
        static func hex(_ data:Data)->String { CryptoKit.SHA256.hash(data:data).map { String(format:"%02x",$0) }.joined() }
    }
    static func fastAPIEndpoint(for endpoint: URL) -> URL? {
        guard var parts=URLComponents(url:endpoint,resolvingAgainstBaseURL:false) else{return nil}
        let localFastAPI=(endpoint.scheme == "http" && (endpoint.port == 8788 || endpoint.port == 8790))
        let hostedFastAPI=RezillaTransportPolicy.acceptsHostedEndpoint(endpoint)
        guard localFastAPI || hostedFastAPI else{return nil}
        if localFastAPI { parts.port=8790 }
        parts.path="/";parts.query=nil;parts.fragment=nil
        return parts.url
    }

    static func hostedAccessKey(for endpoint: URL) -> String? {
        #if DEBUG || REZILLA_WEARABLES
        guard RezillaTransportPolicy.acceptsHostedEndpoint(endpoint) else { return nil }
        let key=RezillaAccessKey.load()
        return key.isEmpty ? nil : key
        #else
        return nil
        #endif
    }

    static func scanV2(photo: Data?, query: String, gtin: String?, purchaseCents: Int?, condition: String, endpoint: URL) async throws -> ServerResult {
        guard var parts=URLComponents(url:endpoint,resolvingAgainstBaseURL:false) else { throw Issue("Invalid FastAPI address.") }
        parts.scheme = parts.scheme == "https" ? "wss" : "ws"
        parts.path = "/api/v2/scan/ws"
        guard let url=parts.url else { throw Issue("Invalid FastAPI address.") }
        var request=URLRequest(url:url)
        if let accessKey=hostedAccessKey(for:endpoint) { request.setValue(accessKey,forHTTPHeaderField:"X-Rezilla-Access-Key") }
        let redirectGuard=RezillaRedirectGuard()
        let session=URLSession(configuration:.ephemeral,delegate:redirectGuard,delegateQueue:nil)
        let socket=session.webSocketTask(with:request);socket.resume()
        let scanID=UUID().uuidString.replacingOccurrences(of:"-",with:"").lowercased()
        defer { socket.cancel(with:.normalClosure,reason:nil);session.finishTasksAndInvalidate() }
        let start:[String:Any] = ["v":2,"type":"start","scan_id":scanID,"market":"EBAY_US","currency":"USD","gtin":gtin as Any? ?? NSNull(),"ocr":query.isEmpty ? [] : [["text":query,"confidence":0.9]],"condition":condition.lowercased().replacingOccurrences(of:" ",with:"_"),"purchase_cents":purchaseCents as Any? ?? NSNull(),"reserve_cents":0,"allow_cloud_vision":true,"capture_ms":0]
        try await socket.send(.string(String(data:try JSONSerialization.data(withJSONObject:start),encoding:.utf8)!))
        var listings=[Listing](),name:String?,identitySource:String?
        while true {
            let message=try await socket.receive()
            guard case .string(let text)=message, let data=text.data(using:.utf8), let event=try? JSONSerialization.jsonObject(with:data) as? [String:Any], event["scan_id"] as? String == scanID else { continue }
            switch event["type"] as? String {
            case "need_image":
                guard let photo else { throw Issue("FastAPI requested a photo, but this scan has none.") }
                let payload:[String:Any]=["v":2,"type":"image","scan_id":scanID,"jpeg_base64":photo.base64EncodedString(),"sha256":SHA256.hex(photo)]
                try await socket.send(.string(String(data:try JSONSerialization.data(withJSONObject:payload),encoding:.utf8)!))
            case "matches":
                name=(event["candidates"] as? [[String:Any]])?.first?["name"] as? String
                let decision=event["decision"] as? String ?? "confirm"
                identitySource=decision == "accept" ? (gtin == nil ? "Likely model":"GTIN match") : "eBay visual suggestion"
                listings=(event["listings"] as? [[String:Any]] ?? []).compactMap { row in
                    guard let id=row["id"] as? String,let title=row["title"] as? String,let cents=row["price_cents"] as? Int,cents>0 else{return nil}
                    return Listing(id:id,title:title,condition:row["condition"] as? String ?? "Unknown",price:cents,link:(row["url"] as? String).flatMap(URL.init(string:)),thumbnail:(row["image"] as? String).flatMap(URL.init(string:)))
                }
                if decision == "retake" { return ServerResult(listings:[],name:name,identitySource:"Unverified",choices:[],sandbox:false) }
            case "error": throw Issue("FastAPI scan failed. Please retry.")
            case "done": return ServerResult(listings:listings,name:name,identitySource:identitySource,choices:[],sandbox:false)
            default: continue
            }
        }
    }

    private static func model(_ title: String) -> String? {
        let value = title.lowercased()
        let pattern = #"\b(?:(?:iphone\s*\d{1,2}|galaxy\s*[as]\d{2}|pixel\s*\d{1,2}a?)(?:\s*(?:pro\s*max|pro|mini|plus|ultra|fe|max))?|[a-z]{1,6}-?\d{2,6}[a-z0-9]{0,6})\b"#
        guard let range = value.range(of: pattern, options: .regularExpression) else { return nil }
        return value[range].filter { $0.isLetter || $0.isNumber }
    }

    static func conditionMatches(_ value: String, target: String) -> Bool {
        let condition = value.lowercased()
        switch target {
        case "Used":
            return condition.range(of: #"refurbished|open box|\bnew\b"#, options: .regularExpression) == nil &&
                condition.range(of: #"used|pre[ -]?owned|acceptable|good|very good|excellent"#, options: .regularExpression) != nil
        case "New":
            return condition.range(of: #"\bnew\b"#, options: .regularExpression) != nil &&
                condition.range(of: #"open box|refurbished"#, options: .regularExpression) == nil
        case "Open box":
            return condition.range(of: #"open box"#, options: .regularExpression) != nil
        case "Refurbished":
            return condition.range(of: #"refurbished"#, options: .regularExpression) != nil
        default:
            return false
        }
    }

    static func automaticMatches(_ rows: [Listing], query: String, condition: String = "Used") -> Set<String> {
        let skip = #"\b(defective|parts|broken|untested|as[ -]is|repair|replacement|box only|case only|lot of|bundle|ear ?pads?|compatible with|poster|diecast|no power)\b"#
        let candidates = rows.filter {
            !$0.categories.contains("Cars & Trucks") &&
            ($0.title + " " + $0.condition).range(of: skip, options: [.regularExpression, .caseInsensitive]) == nil
        }
        guard !rows.contains(where: { $0.categories.contains("Cars & Trucks") }) else { return [] }
        // A broad search is not enough to price one model. Ask the seller to
        // enter a model code or select comparable rows manually.
        guard let code = model(query) else { return [] }
        let matching = candidates.filter { model($0.title) == code && conditionMatches($0.condition, target: condition) }
        guard let first = matching.first else { return [] }
        let sameCategory = matching.filter { $0.categories.first == first.categories.first }
        let pool = sameCategory
        guard pool.count >= 3 else { return [] }
        let middle = pool.map(\.price).sorted()[pool.count / 2]
        let similar = pool.filter { $0.price * 10 >= middle * 6 && $0.price * 10 <= middle * 15 }
        guard similar.count >= 3, similar.count > pool.count / 2 else { return [] }
        return Set(similar.map(\.id))
    }

    static func titleMatches(_ rows: [Listing], query: String) -> [Listing] {
        let ignored: Set<String> = ["the","and","for","with","from","into","your","you","this","that","book","edition"]
        let terms = Set(query.lowercased().split { !$0.isLetter && !$0.isNumber }
            .map(String.init).filter { $0.count > 1 && !ignored.contains($0) })
        guard terms.count >= 2 else { return [] }
        let junk = #"\b(?:replacement|case only|box only|for parts|broken|compatible with|lot of|bundle|charger only|manual only)\b"#
        let required = max(2, Int(ceil(Double(terms.count) * 0.67)))
        return rows.filter { row in
            guard (row.title + " " + row.categories.joined(separator: " ")).range(of: junk, options: [.regularExpression, .caseInsensitive]) == nil else { return false }
            let listingTerms = Set(row.title.lowercased().split { !$0.isLetter && !$0.isNumber }.map(String.init))
            return terms.intersection(listingTerms).count >= required
        }
    }
}

extension Market {
    struct ServerResult {
        let listings: [Listing]
        let name, identitySource: String?
        let choices: [String]
        let sandbox: Bool
        var allListings: [Listing] = []
    }

    private struct ServerPage: Decodable {
        struct Item: Decodable {
            let title, price, condition: String
            let link, image: URL?
            let categories: [String]?
        }
        struct Identity: Decodable { let name, source: String; let choices: [String]? }
        let items: [Item]
        let allListings: [Item]?
        let identity: Identity?
        let sandbox: Bool
    }

    static func searchEndpoint(_ link: String) -> URL? {
        guard var url = URLComponents(string: link.trimmingCharacters(in: .whitespacesAndNewlines)),
              let host = url.host, !host.isEmpty,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil else { return nil }
        #if DEBUG
        let octets = host.split(separator: ".").compactMap { UInt8($0) }
        let privateIPv4 = octets.count == 4 &&
            (octets[0] == 10 || (octets[0] == 192 && octets[1] == 168) ||
             (octets[0] == 172 && (16...31).contains(octets[1])))
        let localHTTP = url.scheme == "http" && (["localhost", "127.0.0.1"].contains(host) || privateIPv4)
        guard url.scheme == "https" || localHTTP else { return nil }
        #else
        guard url.scheme == "https" else { return nil }
        #endif
        if !url.path.hasSuffix("/") { url.path += "/" }
        url.path += "search"
        return url.url
    }

    static func conditionEndpoint(_ link: String) -> URL? {
        guard var endpoint = searchEndpoint(link), var components = URLComponents(url: endpoint, resolvingAgainstBaseURL: false) else { return nil }
        components.path = String(components.path.dropLast("search".count)) + "condition"
        endpoint = components.url ?? endpoint
        return endpoint
    }

    static func assessCondition(_ description: String, endpoint: URL) async -> ConditionAssessment? {
        guard var origin = URLComponents(url: endpoint, resolvingAgainstBaseURL: false) else { return nil }
        origin.path = ""
        var request = URLRequest(url: endpoint, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 20)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(origin.string, forHTTPHeaderField: "Origin")
        request.httpBody = try? JSONEncoder().encode(["description": description])
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        guard let assessment = try? JSONDecoder().decode(ConditionAssessment.self, from: data),
              (0...10_000).contains(assessment.reserve), assessment.summary.count <= 100 else { return nil }
        return assessment
    }

    struct PhotoCheck {
        let scanID: String?
        let identitySource: String?
        let condition: String
        let visibleDefects: String
        let fallback: Bool
        let gtinMatched: Bool
    }

    private struct PhotoCheckPage: Decodable {
        struct Identity: Decodable { let source: String }
        let scanId: String?
        let identity: Identity?
        let condition: String?
        let visibleDefects: String?
        let fallback: Bool?
        let gtinMatched: Bool?
    }

    static func identify(photo: Data, gtin: String?, endpoint: URL) async throws -> PhotoCheck {
        guard var components = URLComponents(url: endpoint, resolvingAgainstBaseURL: false) else {
            throw Issue("Invalid Rezilla server link.")
        }
        components.path = String(components.path.dropLast("search".count)) + "identify"
        guard let url = components.url,
              var origin = URLComponents(url: endpoint, resolvingAgainstBaseURL: false) else {
            throw Issue("Invalid Rezilla server link.")
        }
        origin.path = ""
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 35)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(origin.string, forHTTPHeaderField: "Origin")
        var body = ["image": photo.base64EncodedString()]
        if let crop = detailCrop(photo) { body["crop"] = crop.base64EncodedString() }
        if let gtin { body["gtin"] = gtin }
        request.httpBody = try JSONEncoder().encode(body)
        let (data, response) = try await URLSession.shared.data(for: request)
        guard (response as? HTTPURLResponse)?.statusCode == 200,
              let page = try? JSONDecoder().decode(PhotoCheckPage.self, from: data) else {
            throw Issue("Could not identify the photo. Try again.")
        }
        return PhotoCheck(scanID: page.scanId, identitySource: page.identity?.source,
                          condition: page.condition ?? "Unclear", visibleDefects: page.visibleDefects ?? "",
                          fallback: page.fallback ?? false, gtinMatched: page.gtinMatched ?? false)
    }

    static func search(photo: Data?, query: String, endpoint: URL, scanID: String? = nil) async throws -> ServerResult {
        guard var origin = URLComponents(url: endpoint, resolvingAgainstBaseURL: false) else {
            throw Issue("Invalid Rezilla server link.")
        }
        origin.path = ""
        var request = URLRequest(url: endpoint, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 100)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(origin.string, forHTTPHeaderField: "Origin")
        var body = photo.map { ["image": $0.base64EncodedString()] } ?? ["query": query]
        if let scanID { body["scanId"] = scanID }
        request.httpBody = try JSONEncoder().encode(body)
        let (data, response) = try await URLSession.shared.data(for: request)
        guard (response as? HTTPURLResponse)?.statusCode == 200 else {
            struct Failure: Decodable { let error: String }
            throw Issue((try? JSONDecoder().decode(Failure.self, from: data))?.error ?? "Rezilla search failed.")
        }
        let page = try JSONDecoder().decode(ServerPage.self, from: data)
        func convert(_ items: [ServerPage.Item]) -> [Listing] {
            items.enumerated().compactMap { index, item -> Listing? in
            guard let price = cents(item.price), price > 0 else { return nil }
            return Listing(id: String(index), title: item.title, condition: item.condition, price: price,
                           link: item.link, thumbnail: item.image, categories: item.categories ?? [])
            }
        }
        let listings = convert(page.items)
        let allListings = convert(page.allListings ?? page.items)
        return ServerResult(listings: listings, name: page.identity?.name,
                            identitySource: page.identity?.source,
                            choices: page.identity?.choices ?? [], sandbox: page.sandbox,
                            allListings: allListings)
    }
}
