import SwiftUI
import UIKit
import PhotosUI
import AVFoundation
import AppIntents
import Vision
import CoreImage

@MainActor
final class ScanRequests: ObservableObject {
    static let shared = ScanRequests()
    struct Request {
        let id = UUID()
        let cost: String
        let created = Date()
    }
    @Published var pending: Request?
}

private func barcodeGTIN(in image: UIImage) -> String? {
    guard let cgImage = image.cgImage else { return nil }
    let request = VNDetectBarcodesRequest()
    request.symbologies = [.ean8, .ean13, .upce, .itf14]
    do {
        try VNImageRequestHandler(cgImage: cgImage, orientation: visionOrientation(image.imageOrientation)).perform([request])
        return request.results?.compactMap(\.payloadStringValue)
            .first(where: { $0.range(of: #"^(?:\d{8}|\d{12,14})$"#, options: .regularExpression) != nil })
    } catch {
        return nil
    }
}

private func visionOrientation(_ orientation: UIImage.Orientation) -> CGImagePropertyOrientation {
    switch orientation {
    case .down: return .down
    case .left: return .left
    case .right: return .right
    case .upMirrored: return .upMirrored
    case .downMirrored: return .downMirrored
    case .leftMirrored: return .leftMirrored
    case .rightMirrored: return .rightMirrored
    default: return .up
    }
}

private func foregroundCrop(in image: UIImage) -> UIImage {
    guard let cgImage=image.cgImage else { return image }
    let request=VNGenerateForegroundInstanceMaskRequest()
    let handler=VNImageRequestHandler(cgImage:cgImage,orientation:visionOrientation(image.imageOrientation))
    do {
        try handler.perform([request])
        guard let observation=request.results?.first,
              let instance=observation.allInstances.compactMap({ id -> (CVPixelBuffer, Int)? in
                  guard let buffer=try? observation.generateMaskedImage(ofInstances:[id],from:handler,croppedToInstancesExtent:true) else { return nil }
                  return (buffer,CVPixelBufferGetWidth(buffer)*CVPixelBufferGetHeight(buffer))
              }).max(by: { $0.1 < $1.1 }) else { return image }
        let buffer=instance.0
        let ci=CIImage(cvPixelBuffer:buffer)
        return CIContext().createCGImage(ci,from:ci.extent).map(UIImage.init(cgImage:)) ?? image
    } catch { return image }
}

private func uprightImage(_ image:UIImage) -> UIImage {
    guard image.imageOrientation != .up else { return image }
    let format=UIGraphicsImageRendererFormat();format.scale=1
    return UIGraphicsImageRenderer(size:image.size,format:format).image { _ in image.draw(in:CGRect(origin:.zero,size:image.size)) }
}

private func ocrHints(in image: UIImage) -> ([Market.FastOCRHint], UIImage?) {
    guard let cgImage=image.cgImage else { return ([],nil) }
    let started=Date()
    var hints=[Market.FastOCRHint](),seen=Set<String>(),labelRetry:UIImage?
    func read(_ source:CGImage,_ orientation:CGImagePropertyOrientation,_ height:Float,_ region:String) -> ([VNRecognizedTextObservation],Set<String>) {
        let groupBase=(hints.map(\.group).max() ?? -1)+1
        let request=VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = false
        request.recognitionLanguages = ["en-US"]
        request.minimumTextHeight = height
        guard (try? VNImageRequestHandler(cgImage:source,orientation:orientation).perform([request])) != nil else { return ([],[]) }
        let observations=(request.results ?? []).sorted {
            if abs($0.boundingBox.midY - $1.boundingBox.midY) > max($0.boundingBox.height,$1.boundingBox.height) {
                return $0.boundingBox.midY > $1.boundingBox.midY
            }
            return $0.boundingBox.minX < $1.boundingBox.minX
        }
        var strong=Set<String>(),groupBounds=[CGRect](),groupLineCounts=[Int]()
        for row in observations where row.confidence >= 0.5 {
            guard let value=row.topCandidates(1).first?.string.trimmingCharacters(in:.whitespacesAndNewlines),value.count>1 else { continue }
            let box=row.boundingBox
            let groupIndex=groupBounds.firstIndex { prior in
                let horizontal=max(0,min(prior.maxX,box.maxX)-max(prior.minX,box.minX))
                let narrower=max(0.001,min(prior.width,box.width))
                let verticalGap=max(0,max(prior.minY,box.minY)-min(prior.maxY,box.maxY))
                return horizontal/narrower >= 0.5 && verticalGap <= max(prior.height,box.height)
            } ?? groupBounds.count
            if groupIndex == groupBounds.count {
                groupBounds.append(box);groupLineCounts.append(0)
            } else { groupBounds[groupIndex]=groupBounds[groupIndex].union(box) }
            if seen.insert(value.lowercased()).inserted {
                let hintType=value.range(of:#"\b[A-Z]{1,6}[- ]?\d{2,8}[A-Z0-9]*\b|\bISBN\b"#,options:.regularExpression) != nil ? "model":"raw"
                let lineNumber=groupLineCounts[groupIndex]
                groupLineCounts[groupIndex]+=1
                hints.append(.init(text:value,type:hintType,confidence:Double(row.confidence),region:region,group:groupBase+groupIndex,line:lineNumber))
            } else if region == "label", let duplicate=hints.firstIndex(where:{$0.text.caseInsensitiveCompare(value) == .orderedSame}) {
                let prior=hints[duplicate]
                hints[duplicate] = .init(text:prior.text,type:prior.type,confidence:max(prior.confidence,Double(row.confidence)),
                                       region:"label",group:groupBase+groupIndex,line:groupLineCounts[groupIndex])
                groupLineCounts[groupIndex]+=1
            }
            if row.confidence >= 0.8 { strong.formUnion(value.lowercased().split(whereSeparator:{ !$0.isLetter && !$0.isNumber }).map(String.init)) }
            if hints.count >= 20 { break }
        }
        return (observations,strong)
    }
    let (initial,strong)=read(cgImage,.up,0.008,"foreground")
    if strong.count < 2, !initial.isEmpty, Date().timeIntervalSince(started) < 0.6 {
        var blocks=[(box:CGRect,rows:[VNRecognizedTextObservation])]()
        for row in initial {
            let box=row.boundingBox
            if let index=blocks.firstIndex(where:{ block in
                let overlap=max(0,min(block.box.maxX,box.maxX)-max(block.box.minX,box.minX))
                let narrower=max(0.001,min(block.box.width,box.width))
                let gap=max(0,max(block.box.minY,box.minY)-min(block.box.maxY,box.maxY))
                return overlap/narrower >= 0.5 && gap <= max(block.box.height,box.height)
            }) {
                blocks[index].box=blocks[index].box.union(box)
                blocks[index].rows.append(row)
            } else { blocks.append((box,[row])) }
        }
        let center=CGPoint(x:0.5,y:0.5)
        let best=blocks.max { left,right in
            left.rows.count == right.rows.count
                ? hypot(left.box.midX-center.x,left.box.midY-center.y) > hypot(right.box.midX-center.x,right.box.midY-center.y)
                : left.rows.count < right.rows.count
        }!
        var box=best.box
        box=box.insetBy(dx:-box.width*0.15,dy:-box.height*0.15).intersection(CGRect(x:0,y:0,width:1,height:1))
        let cropRect=CGRect(x:box.minX*CGFloat(cgImage.width),y:(1-box.maxY)*CGFloat(cgImage.height),width:box.width*CGFloat(cgImage.width),height:box.height*CGFloat(cgImage.height)).integral
        if let crop=cgImage.cropping(to:cropRect),crop.width>0,crop.height>0 {
            let source=UIImage(cgImage:crop)
            let factor=min(2.0,2048.0/Double(max(crop.width,crop.height)))
            let target=CGSize(width:Double(crop.width)*factor,height:Double(crop.height)*factor)
            let format=UIGraphicsImageRendererFormat();format.scale=1
            let label=UIGraphicsImageRenderer(size:target,format:format).image { _ in source.draw(in:CGRect(origin:.zero,size:target)) }
            labelRetry=label
            if let enlarged=label.cgImage { _=read(enlarged,.up,0.004,"label") }
        }
    }
    if strong.count < 2, Date().timeIntervalSince(started) < 0.6 {
        for orientation:CGImagePropertyOrientation in [.left,.right,.down] {
            if Date().timeIntervalSince(started) >= 0.6 { break }
            _=read(cgImage,orientation,0.008,"foreground")
        }
    }
    return (hints,labelRetry)
}

private func boundedJPEG(_ image:UIImage) async -> Data? {
    var size=640.0
    for _ in 0..<12 {
        guard let small=await image.byPreparingThumbnail(ofSize:CGSize(width:size,height:size)) else { return nil }
        for quality:CGFloat in [0.8,0.65,0.5] {
            if let data=small.jpegData(compressionQuality:quality),data.count<=160_000 { return data }
        }
        size *= 0.8
    }
    return nil
}

private func visualLabels(in image: UIImage) -> [(String,Double)] {
    guard let cgImage=image.cgImage else { return [] }
    let request=VNClassifyImageRequest()
    do {
        try VNImageRequestHandler(cgImage:cgImage,orientation:visionOrientation(image.imageOrientation)).perform([request])
        return (request.results ?? []).filter { $0.confidence >= 0.12 }.prefix(5).map { ($0.identifier,Double($0.confidence)) }
    } catch {
        return []
    }
}

#if REZILLA_WEARABLES
struct ScanDealIntent: AppIntent {
    static var title: LocalizedStringResource = "Scan a deal"
    static var description = IntentDescription("Capture one photo from your glasses and send it to eBay for a resale estimate.")
    static var openAppWhenRun: Bool = true

    @Parameter(title: "Buy price in US dollars", requestValueDialog: "What is the buy price in dollars?")
    var price: Double

    @MainActor
    func perform() async throws -> some IntentResult & ProvidesDialog {
        guard price.isFinite, price >= 0, price < 10000000 else {
            return .result(dialog: "Enter a valid buy price.")
        }
        guard UserDefaults.standard.bool(forKey: "voiceCapture") else {
            return .result(dialog: "Enable Siri scans in Rezilla settings first.")
        }
        let amount = String(format: "%.2f", locale: Locale(identifier: "en_US_POSIX"), price)
        ScanRequests.shared.pending = .init(cost: amount)
        return .result(dialog: "Look at the item and hold still.")
    }
}

struct DealShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: ScanDealIntent(), phrases: [
            "Scan a deal with \(.applicationName)",
            "Check a price with \(.applicationName)"
        ], shortTitle: "Scan a deal", systemImageName: "viewfinder")
    }
}
#endif

@main
struct RezillaApp: App {
    var body: some Scene {
        WindowGroup {
            Scanner().onAppear {
                #if REZILLA_WEARABLES
                #if DEBUG
                guard ProcessInfo.processInfo.arguments.contains("--mock-capture") else { return }
                NSLog("REZILLA_TEST_LAUNCH")
                Task {
                    do {
                        try Glasses.shared.simulate()
                        NSLog("REZILLA_MOCK_ENABLED")
                        var frameCount = 0
                        try await Glasses.shared.startPreview { _ in frameCount += 1 }
                        for _ in 0..<50 where frameCount == 0 {
                            try await Task.sleep(for: .milliseconds(100))
                        }
                        NSLog("REZILLA_MOCK_STREAM frames=%d", frameCount)
                        Glasses.shared.stopPreview()
                        let image = try await Glasses.shared.snapshot()
                        NSLog("REZILLA_MOCK_CAPTURE_OK bytes=%d jpeg=%@", image.count, image.starts(with: [0xff, 0xd8]) ? "yes" : "no")
                    } catch {
                        NSLog("REZILLA_MOCK_CAPTURE_FAILED %@", String(describing: error))
                    }
                }
                #endif
                #endif
            }
        }
    }
}

@MainActor
struct Scanner: View {
    @Environment(\.scenePhase) private var scenePhase
    @ObservedObject private var requests = ScanRequests.shared
    @AppStorage("voiceCapture") private var voiceCapture = false
    #if REZILLA_WEARABLES
    private let glasses = Glasses.shared
    #endif
    @AppStorage("serverURL") private var serverURL = "https://rezilla-api.onrender.com"
    #if DEBUG || REZILLA_WEARABLES
    @State private var apiAccessKey = RezillaAccessKey.load()
    #endif
    @State private var settings = false
    @State private var busy = false
    @State private var notice = ""
    @State private var query = ""
    @State private var cost = ""
    @State private var defects = ""
    @State private var recentSales = ""
    @AppStorage("itemCondition") private var itemCondition = "Used"
    @State private var conditionAssessment: ConditionAssessment?
    @State private var assessedDescription = ""
    @State private var conditionUnavailableDescription = ""
    @State private var conditionTask: Task<Void, Never>?
    @State private var rows: [Listing] = []
    @State private var allRows: [Listing] = []
    @State private var fastDecision: Market.FastScanDecision?
    @State private var speechSynthesizer=AVSpeechSynthesizer()
    @State private var chosen = Set<String>()
    @State private var identityConfirmed = false
    @State private var identityChoices: [String] = []
    @State private var demo = false
    @State private var cameraPresented = false
    @State private var picture: PhotosPickerItem?
    @State private var preview: UIImage?
    @AppStorage("fees") private var fees = "15"
    @AppStorage("extras") private var extras = "8"
    @AppStorage("goal") private var goal = "20"
    @AppStorage("savedScans") private var savedScansData = Data()
    @State private var currentScanID = UUID().uuidString
    @State private var historyOpen = false
    @State private var showClearHistory = false
    @State private var listingDraftOpen = false
    @State private var listingTitle = ""
    @State private var listingPrice = ""
    @State private var listingCondition = "Used"
    @State private var listingDescription = ""
    @State private var streamFrame: UIImage?
    @State private var streamPreviewActive = false
    #if DEBUG
    @State private var mockLiveStarted = false
    @State private var mockPicture: PhotosPickerItem?
    @State private var mockCapturePreview: UIImage?
    #endif

    private var savedScans: [SavedScan] {
        (try? JSONDecoder().decode([SavedScan].self, from: savedScansData)) ?? []
    }
    private var effectiveServerURL: String {
        #if DEBUG
        if let override=ProcessInfo.processInfo.environment["REZILLA_SERVER_URL"],
           Market.searchEndpoint(override) != nil { return override }
        return serverURL
        #else
        return "https://rezilla-api.onrender.com"
        #endif
    }
    private let mint = Color(red: 0.48, green: 0.98, blue: 0.73)

    private var comparableRows: [Listing] { rows.filter { Market.conditionMatches($0.condition, target: itemCondition) } }
    private var visibleResultRows: [Listing] { allRows.filter { Market.conditionMatches($0.condition, target: itemCondition) } }
    private var visibleSoldRows: [Market.FastScanDecision.ResultListing] {
        (fastDecision?.sold_listings ?? []).filter { Market.conditionMatches($0.condition, target: itemCondition) }
    }
    private var matches: [Listing] { comparableRows.filter { chosen.contains($0.id) } }
    private var compCountForVerdict: Int {
        if let sold=parseSoldPrices(recentSales),!sold.isEmpty { return sold.count }
        return matches.count
    }
    private var conditionReserve: ConditionReserve {
        if assessedDescription == defects.trimmingCharacters(in: .whitespacesAndNewlines), let conditionAssessment {
            return ConditionReserve(amount: conditionAssessment.reserve, labels: [conditionAssessment.summary].filter { !$0.isEmpty })
        }
        return ConditionReserve(defects)
    }
    private var fastEstimate: FastEstimate? {
        guard fastDecision?.isConfirmed == true, fastCompCount > 0 else { return nil }
        return FastEstimate(salePrice: fastSalePrice, buyCents: cents(cost),
                            feeCents: cents(fees) ?? 1_500, shippingCents: cents(extras) ?? 800,
                            conditionReserveCents: conditionReserve.amount,
                            targetProfitCents: cents(goal) ?? 2_000, targetROI: 0,
                            gateSkipped: fastGateSkipped)
    }
    private var selectedFastCondition: Market.FastScanDecision.ConditionOption? {
        fastDecision?.condition_options?.first { $0.condition.lowercased() == itemCondition.lowercased() }
    }
    private var fastCompCount: Int {
        selectedFastCondition?.comp_count ?? fastDecision?.comp_count ?? 0
    }
    private var fastMedian: Double? {
        selectedFastCondition != nil ? selectedFastCondition?.median : fastDecision?.median
    }
    private var fastSalePrice: Double? {
        selectedFastCondition?.estimated_sale_price ?? fastDecision?.estimated_sale_price ?? fastMedian
    }
    private var fastGateSkipped: Bool {
        (selectedFastCondition?.valuation_source ?? fastDecision?.valuation_source) == "active_gate_skip"
    }
    private var fastLowConfidence: Bool {
        selectedFastCondition?.low_confidence ?? fastDecision?.low_confidence ?? false
    }
    private var soldLookupFailureNote: String? {
        guard let outcome = fastDecision?.sold_lookup_outcome else { return nil }
        let label: String
        switch outcome {
        case "rate_limited": label = "rate limited"
        case "timeout": label = "timed out"
        case "unavailable": label = "temporarily unavailable"
        case "invalid_response": label = "returned invalid data"
        default: return nil
        }
        return "Sold comps \(label); using active eBay asks."
    }
    private var fastPricingBasis: String {
        selectedFastCondition?.pricing_basis ?? fastDecision?.pricing_basis ?? "active_asking"
    }
    private var fastSourceSummary: String {
        guard let fast=fastDecision else { return "" }
        if !fast.isConfirmed {
            let candidates=fast.listings?.count ?? 0
            return "No solid match. \(candidates) active eBay candidates; not used for pricing. Sold comps not searched."
        }
        let identityNote = fast.identity_level == "category" ? "Category estimate · " : fast.identity_level == "visual" ? "Visual estimate · " : ""
        guard fastCompCount > 0 else {
            let candidates=fast.listings?.count ?? 0
            if let soldLookupFailureNote {
                return "\(soldLookupFailureNote) No \(itemCondition.lowercased()) active comps; no verdict."
            }
            return "No \(itemCondition.lowercased()) comps for pricing. \(candidates) eBay candidates returned; none used."
        }
        let source=fastPricingBasis == "sold" ? "sold comp" : "active eBay listing"
        let sample=fastCompCount == 1 ? source : source + "s"
        let confidence=(fastLowConfidence || fastCompCount < 3) ? " · low confidence" : ""
        let gateNote=fastGateSkipped ? " · active margin gate" : ""
        let fallbackNote = fastPricingBasis == "sold" ? "" : soldLookupFailureNote.map { " · \($0)" } ?? ""
        return identityNote + "\(fastCompCount) matching \(sample)\(gateNote)\(confidence)\(fallbackNote)"
    }
    private var fastP25: Double? {
        selectedFastCondition != nil ? selectedFastCondition?.p25 : fastDecision?.p25
    }
    private var fastP75: Double? {
        selectedFastCondition != nil ? selectedFastCondition?.p75 : fastDecision?.p75
    }
    private var conditionNote: String {
        let description = defects.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !description.isEmpty else { return "Describe defects or use keyboard dictation to add a condition reserve." }
        let reserve = conditionReserve
        if assessedDescription == description, conditionAssessment != nil {
            return reserve.amount > 0
                ? "Model reserve \(usd(reserve.amount)) · \(reserve.labels.joined(separator: ", "))"
                : "No repair reserve suggested."
        }
        if conditionUnavailableDescription == description {
            return reserve.amount > 0
                ? "Rule-based reserve \(usd(reserve.amount)) · model unavailable."
                : "Model unavailable; review condition manually."
        }
        return reserve.amount > 0
            ? "Quick reserve \(usd(reserve.amount)) · checking description…"
            : "Checking defect description…"
    }
    private var estimate: Estimate? {
        guard identityConfirmed || matches.count >= 3 else { return nil }
        let reserve = conditionReserve.amount
        let combined = (cents(extras) ?? 0) + reserve
        return Estimate(prices: matches.map(\.price), cost: cost,
                        extras: String(format: "%.2f", Double(combined) / 100), percent: fees, target: goal,
                        soldPrices: parseSoldPrices(recentSales))
    }

    private var salesNote: String {
        let values = parseSoldPrices(recentSales)
        if recentSales.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return "Add at least 3 recent sold prices. Clear the field to use active asking prices."
        }
        guard let values, !values.isEmpty else { return "Enter at least 3 valid positive USD prices, separated by spaces or commas." }
        return "Using the median of \(values.count) sold prices; this replaces active asks and the 10% discount."
    }

    private var estimateKey: String {
        [cost, fees, extras, goal, itemCondition, recentSales, chosen.sorted().joined(separator: ",")].joined(separator: "|")
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    HStack {
                        if let preview {
                            Image(uiImage: preview).resizable().scaledToFill()
                                .frame(width: 60, height: 64).clipShape(.rect(cornerRadius: 10))
                        }
                        Text("Buy price").font(.headline)
                        Spacer()
                        Text("$")
                        TextField("0.00", text: $cost).keyboardType(.decimalPad)
                            .font(.title2.bold()).multilineTextAlignment(.trailing)
                            .frame(maxWidth: 115)
                    }
                    Picker("Item condition", selection: $itemCondition) {
                        Text("Used").tag("Used")
                        Text("New").tag("New")
                        Text("Open box").tag("Open box")
                        Text("Refurbished").tag("Refurbished")
                    }
                    TextField("Defects or missing parts", text: $defects, axis: .vertical)
                        .lineLimit(1...3)
                        .textInputAutocapitalization(.sentences)
                        .autocorrectionDisabled(false)
                    Text(conditionNote).font(.footnote).foregroundStyle(.secondary)
                    DisclosureGroup("Use recent sold prices") {
                        TextField("85 90 100", text: $recentSales, axis: .vertical)
                            .lineLimit(1...3).keyboardType(.numbersAndPunctuation)
                        Text(salesNote).font(.footnote).foregroundStyle(.secondary)
                    }
                    if UIImagePickerController.isSourceTypeAvailable(.camera) {
                        Button {
                            if Market.searchEndpoint(effectiveServerURL) == nil {
                                settings = true
                            } else {
                                cameraPresented = true
                            }
                        } label: {
                            Label("Scan with iPhone Camera", systemImage: "camera")
                                .font(.headline).frame(maxWidth: .infinity).padding(.vertical, 9)
                        }.buttonStyle(.borderedProminent).foregroundStyle(.black)
                    }
                    #if REZILLA_WEARABLES
                    Button { lookup(fromGlasses: true) } label: {
                        Label("Scan with Ray-Ban Meta", systemImage: "viewfinder")
                            .font(.headline).frame(maxWidth: .infinity).padding(.vertical, 9)
                    }.buttonStyle(.bordered)
                    #endif
                    HStack {
                        PhotosPicker(selection: $picture, matching: .images) {
                            Label("Use photo", systemImage: "photo")
                        }
                        Spacer()
                        #if REZILLA_WEARABLES
                        Button("Connect glasses") {
                            run {
                                try await glasses.connect()
                                notice = "Finish any prompts in Meta AI, then tap Scan."
                            }
                        }
                        #endif
                    }.buttonStyle(.borderless)
                    HStack {
                        TextField("Brand and model", text: $query).onSubmit { lookup() }
                        Button("Search") { lookup() }.disabled(trimmed.isEmpty)
                    }
                } footer: {
                    Text("Scanning sends one photo to eBay. Keep the item centered until results appear.")
                }
                if busy { ProgressView("Working…") }
                if !notice.isEmpty { Text(notice).foregroundStyle(.orange) }
                if !identityChoices.isEmpty {
                    Section("Choose the matching version") {
                        ForEach(identityChoices, id: \.self) { choice in
                            Button(choice) {
                                query = choice
                                lookup()
                            }
                        }
                    }
                }
                if demo { Text("Example only · Fictional prices").foregroundStyle(.orange) }
                historySection
                if !rows.isEmpty || !allRows.isEmpty || fastDecision != nil {
                    summary
                    if !allRows.isEmpty {
                        Section("\(fastDecision?.isConfirmed == true ? "Active eBay listings" : "Active eBay candidates") · \(itemCondition) · \(visibleResultRows.count)") {
                            if visibleResultRows.isEmpty {
                                Text("No \(itemCondition.lowercased()) active eBay listings. \(allRows.count) eBay candidates returned; candidates only count as comps when item and condition match.")
                                    .foregroundStyle(.secondary)
                            } else {
                                ForEach(visibleResultRows) { row in listing(row, showSelection: false) }
                            }
                        }
                    }
                    if !visibleSoldRows.isEmpty {
                        Section("Sold comps · \(itemCondition) · \(visibleSoldRows.count)") {
                            ForEach(visibleSoldRows) { row in
                                HStack {
                                    VStack(alignment: .leading) {
                                        Text(row.title).lineLimit(2)
                                        if let date=row.sold_at { Text("Sold \(date)").font(.caption).foregroundStyle(.secondary) }
                                    }
                                    Spacer()
                                    Text(usd(row.price_cents)).fontWeight(.semibold)
                                }
                                if let link=row.url.flatMap(URL.init(string:)) {
                                    Link("View eBay sale",destination:link).font(.caption)
                                }
                            }
                        }
                    }
                    if let options = fastDecision?.condition_options {
                        let alternatives = options.filter { $0.condition.lowercased() != itemCondition.lowercased() }
                        if !alternatives.isEmpty {
                            Section("Other condition checks") {
                                ForEach(alternatives, id: \.condition) { option in
                                    let conditionName = option.condition == "open box" ? "Open box" : option.condition.capitalized
                                    let estimate = FastEstimate(salePrice: option.estimated_sale_price ?? option.median, buyCents: cents(cost),
                                                                feeCents: cents(fees) ?? 1_500,
                                                                shippingCents: cents(extras) ?? 800,
                                                                conditionReserveCents: conditionReserve.amount,
                                                                targetProfitCents: cents(goal) ?? 2_000,
                                                                targetROI: 0,
                                                                gateSkipped: option.valuation_source == "active_gate_skip")
                                    HStack {
                                        VStack(alignment: .leading) {
                                            Text(conditionName)
                                            Text(option.comp_count == 0 ? "No matching comps" : "\(option.comp_count) \((option.pricing_basis ?? "active_asking") == "sold" ? "sold comps" : "active listings")\((option.low_confidence ?? (option.comp_count < 3)) ? " · low confidence" : "")")
                                                .font(.caption).foregroundStyle(.secondary)
                                        }
                                        Spacer()
                                        Text(option.comp_count == 0 ? "No comps" : estimate?.verdict ?? "Enter buy price")
                                            .font(.headline)
                                            .foregroundStyle(estimate?.verdict == "YES" ? .green : .primary)
                                    }
                                }
                            }
                        }
                    }
                    if !rows.isEmpty {
                        Section {
                            DisclosureGroup("Pricing comps · \(matches.count) selected") {
                                Text("Comparable listings used for the estimate.")
                                    .font(.subheadline).foregroundStyle(.secondary)
                                ForEach(comparableRows) { row in listing(row) }
                            }
                        }
                    }
                } else if !busy {
                    Button("Try a sample deal", action: loadSampleDeal)
                }
            }
            .onChange(of: defects) { _, value in
                classifyCondition(value)
            }
            .onChange(of: itemCondition) { _, _ in
                guard !demo, !rows.isEmpty else { return }
                chosen = identityConfirmed
                    ? Set(comparableRows.map(\.id))
                    : Market.automaticMatches(rows, query: trimmed, condition: itemCondition)
            }
            .onChange(of: serverURL) { _, _ in classifyCondition(defects) }
            .disabled(busy)
            .scrollDismissesKeyboard(.immediately)
            .navigationTitle("Rezilla")
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("New") { reset(); query = ""; cost = ""; defects = ""; recentSales = ""; notice = "" }.disabled(busy)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Settings", systemImage: "gearshape") { settings = true }
                }
            }
            .sheet(isPresented: $settings) { preferences }
            .sheet(isPresented: $listingDraftOpen) { listingDraft }
            .confirmationDialog("Clear all saved scans?", isPresented: $showClearHistory, titleVisibility: .visible) {
                Button("Clear history", role: .destructive) {
                    savedScansData = Data()
                }
            }
            .fullScreenCover(isPresented: $cameraPresented) {
                PhoneCamera { image in
                    cameraPresented = false
                    if let image { lookup(capturedImage: image) }
                }.ignoresSafeArea()
            }
            .onChange(of: picture) { _, item in
                if let item { lookup(item: item); picture = nil }
            }
            .task(id: estimateKey) {
                guard !demo, estimate != nil else { return }
                do { try await Task.sleep(for: .milliseconds(850)) } catch { return }
                guard !Task.isCancelled else { return }
                saveCurrentScan()
            }
            #if REZILLA_WEARABLES
            .onChange(of: requests.pending?.id, initial: true) { _, _ in processRequest() }
            .onChange(of: scenePhase) { _, _ in processRequest() }
            .onOpenURL { url in
                Task {
                    do { try await glasses.callback(url) }
                    catch { notice = error.localizedDescription }
                }
            }
            #endif
            .onAppear {
                #if DEBUG
                #if targetEnvironment(simulator)
                if serverURL.isEmpty { serverURL = "http://127.0.0.1:8787/" }
                #endif
                if ProcessInfo.processInfo.arguments.contains("--sample-deal") {
                    loadSampleDeal()
                    return
                }
                if ProcessInfo.processInfo.arguments.contains("--sample-no-deal") {
                    loadSampleDeal()
                    cost = "100"
                    return
                }
                #if REZILLA_WEARABLES
                guard ProcessInfo.processInfo.arguments.contains("--mock-live"), !mockLiveStarted else { return }
                mockLiveStarted = true
                let autoScan = ProcessInfo.processInfo.arguments.contains("--mock-auto-scan")
                settings = !autoScan
                Task {
                    do {
                        try glasses.simulate()
                        try await glasses.startPreview { image in streamFrame = image }
                        streamPreviewActive = true
                        notice = "Simulated Ray-Ban camera is streaming."
                        if autoScan {
                            lookup(fromGlasses: true)
                        }
                    } catch {
                        notice = error.localizedDescription
                    }
                }
                #endif
                #endif
            }
        }.preferredColorScheme(.dark).tint(mint)
    }

    private var historySection: some View {
        Section {
            DisclosureGroup("Recent scans · \(savedScans.count)", isExpanded: $historyOpen) {
                if savedScans.isEmpty {
                    Text("Your estimates will appear here.")
                        .font(.subheadline).foregroundStyle(.secondary)
                } else {
                    ForEach(savedScans) { scan in
                        HStack {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(scan.name).font(.subheadline.bold()).lineLimit(2)
                                Text(scan.date, style: .date)
                                    .font(.caption).foregroundStyle(.secondary)
                                Text(scan.condition).font(.caption).foregroundStyle(.secondary)
                                if !scan.defects.isEmpty {
                                    Text(scan.defects).font(.caption).foregroundStyle(.secondary).lineLimit(2)
                                }
                            }
                            Spacer()
                            VStack(alignment: .trailing, spacing: 4) {
                                Text(scan.pickUp ? "Yes" : "No")
                                    .font(.subheadline.bold())
                                    .foregroundStyle(scan.pickUp ? mint : Color.orange)
                                Text(usd(scan.profit))
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                            Button {
                                reset()
                                currentScanID = scan.id
                                query = scan.name
                                cost = String(format: "%.2f", Double(scan.buy) / 100)
                                defects = scan.defects
                                itemCondition = scan.condition
                                recentSales = scan.soldPrices.map { String(format: "%.2f", Double($0) / 100) }.joined(separator: " ")
                                lookup(keepSoldPrices: true)
                            } label: {
                                Image(systemName: "arrow.clockwise")
                            }
                            .accessibilityLabel("Recheck \(scan.name)")
                        }
                    }
                    Button("Clear history", role: .destructive) {
                        showClearHistory = true
                    }
                }
            }
        }
    }

    private func saveCurrentScan() {
        guard !demo, let result = estimate, let buy = cents(cost),
              let name = matches.first?.title ?? (trimmed.isEmpty ? nil : trimmed) else { return }
        let record = SavedScan(id: currentScanID, name: name, buy: buy, profit: result.net,
                               pickUp: result.verdict == "Pick up", defects: defects, condition: itemCondition,
                               soldPrices: parseSoldPrices(recentSales) ?? [],
                               date: Date())
        var scans = savedScans.filter { $0.id != currentScanID }
        scans.insert(record, at: 0)
        scans = Array(scans.prefix(30))
        if let data = try? JSONEncoder().encode(scans) { savedScansData = data }
    }

    private var summary: some View {
        Section {
            if let fast=fastDecision {
                let currentVerdict = fastEstimate?.verdict
                let verdictLabel = !fast.isConfirmed ? "Unconfirmed" : fastGateSkipped && cents(cost) == nil ? "Too Low Margin" : currentVerdict == "YES" ? "Yes" : currentVerdict == "NO" ? "No" : fastCompCount == 0 ? "No comps" : "Enter buy price"
                HStack {
                    Text(verdictLabel).font(.largeTitle.bold())
                        .foregroundStyle(currentVerdict == "YES" ? mint : currentVerdict == "NO" ? Color.orange : .secondary)
                    Spacer()
                    Text(fastSourceSummary)
                        .font(.subheadline).foregroundStyle(.secondary)
                }
                if let profit=fastEstimate?.profit { LabeledContent("Estimated profit",value:usd(Int((profit*100).rounded()))).font(.title3.bold()) }
                if let median=fastMedian { LabeledContent(fastPricingBasis == "sold" ? "Median sold price" : "Median asking price",value:usd(Int((median*100).rounded()))) }
                if fastPricingBasis != "sold", let sale=fastSalePrice, let median=fastMedian, abs(sale - median) >= 0.005 {
                    LabeledContent("Estimated resale",value:usd(Int((sale*100).rounded())))
                }
                if let lower=fastP25, let upper=fastP75 {
                    LabeledContent(fastPricingBasis == "sold" ? "Sold price range" : "Typical asking range",value:"\(usd(Int((lower*100).rounded())))–\(usd(Int((upper*100).rounded())))")
                }
                if fastPricingBasis == "sold" {
                    Link("Sold data by SoldComps.io",destination:URL(string:"https://www.soldcomps.io")!)
                }
                if let maxBuy=fastEstimate?.maxBuy { LabeledContent("Max buy price",value:usd(Int((maxBuy*100).rounded()))) }
                if conditionReserve.amount > 0 { LabeledContent("Condition reserve",value:usd(conditionReserve.amount)) }
            } else if let result = estimate {
                HStack {
                    Text(result.verdict == "Pass" ? "No" : "Yes").font(.largeTitle.bold())
                        .foregroundStyle(result.verdict == "Pass" ? Color.orange : mint)
                }
                LabeledContent(conditionReserve.amount > 0 ? "Profit after condition reserve" : "Estimated profit", value: usd(result.net)).font(.title3.bold())
                if conditionReserve.amount > 0 {
                    LabeledContent("Profit before condition reserve", value: usd(result.net + conditionReserve.amount))
                }
                LabeledContent("Max buy for $\(goal) profit", value: result.ceiling < 0 ? "Unreachable" : usd(result.ceiling))
                LabeledContent(result.basedOnSoldPrices ? "Median sold price" : "Median asking price", value: usd(result.median))
                LabeledContent(result.basedOnSoldPrices ? "Sold price range · \(result.compCount) sales" : "Asking range · \(result.compCount) listings",
                               value: "\(usd(result.p25))–\(usd(result.p75))")
                LabeledContent(result.basedOnSoldPrices ? "Expected resale" : "Sale at 10% below median", value: usd(result.sale))
                LabeledContent("Selling fees (\(fees)%)", value: usd(result.fee))
                LabeledContent("Shipping & other costs", value: "$" + extras)
                if conditionReserve.amount > 0 {
                    LabeledContent("Condition reserve", value: usd(conditionReserve.amount))
                }
            } else {
                if !recentSales.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && (parseSoldPrices(recentSales)?.isEmpty ?? true) {
                    Text(salesNote)
                } else if identityConfirmed && compCountForVerdict == 0 {
                    Text("No matching listings for the selected condition.")
                } else if identityConfirmed && cents(cost) == nil {
                    Text("Enter the buy price to see Yes or No.")
                } else {
                    Text(matches.isEmpty ? "No comparable listings found. Try a clearer photo or item title." : "Check your buy price, fees, and shipping costs.")
                }
            }
            if let url = soldURL { Link("Check sold listings on eBay ↗", destination: url) }
                if let result = estimate, !demo, (matches.count >= 3 || result.basedOnSoldPrices) {
                    Button("Create listing draft", systemImage: "square.and.pencil") {
                        prepareListingDraft(result)
                    }
                }
        } footer: {
            Text(estimate?.basedOnSoldPrices == true
                 ? "Based on the sold prices you entered. Verify model, condition, and costs before buying."
                 : "Based on US asking prices before shipping. Verify recent sales and condition before buying.")
        }
    }

    private var listingDraft: some View {
        NavigationStack {
            Form {
                Section("Review listing") {
                    TextField("Title", text: $listingTitle, axis: .vertical)
                        .lineLimit(1...2)
                    TextField("Asking price", text: $listingPrice)
                        .keyboardType(.decimalPad)
                    Picker("Condition", selection: $listingCondition) {
                        Text("Used").tag("Used")
                        Text("New").tag("New")
                        Text("For parts or not working").tag("For parts or not working")
                    }
                    TextEditor(text: $listingDescription).frame(minHeight: 150)
                }
                Section {
                    ShareLink(item: "\(listingTitle)\nPrice: $\(listingPrice)\nCondition: \(listingCondition)\n\n\(listingDescription)") {
                        Label("Share draft details", systemImage: "square.and.arrow.up")
                    }
                    Link(destination: URL(string: "https://www.ebay.com/sl/sell")!) {
                        Label("Continue on eBay", systemImage: "arrow.up.right")
                    }
                } footer: {
                    Text("This is a draft. Verify model, category, item specifics, photos, shipping and returns on eBay before publishing.")
                }
            }
            .navigationTitle("Listing draft")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { listingDraftOpen = false } } }
        }
    }

    private func prepareListingDraft(_ result: Estimate) {
        let name = trimmed.isEmpty ? (matches.first?.title ?? "Used item") : trimmed
        listingTitle = String(name.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression).prefix(80))
        listingPrice = String(format: "%.2f", Double(result.sale) / 100)
        listingCondition = itemCondition
        let issue = defects.trimmingCharacters(in: .whitespacesAndNewlines)
        listingDescription = issue.isEmpty
            ? "\(name). Used item. Please review the photos and item specifics for the exact model, included accessories, and condition."
            : "\(name). Used item. Seller-reported condition: \(issue). Please review the photos and condition details before purchase."
        listingDraftOpen = true
    }

    private func listing(_ row: Listing, showSelection: Bool = true) -> some View {
        HStack {
            HStack {
                if showSelection {
                    Image(systemName: chosen.contains(row.id) ? "checkmark.circle.fill" : "circle")
                }
                if let url = row.thumbnail {
                    AsyncImage(url: url) { image in image.resizable().scaledToFit() }
                        placeholder: { Color.gray.opacity(0.2) }.frame(width: 55, height: 55)
                }
                VStack(alignment: .leading, spacing: 5) {
                    Text(row.title).font(.subheadline).foregroundStyle(.white)
                    Text(usd(row.price) + " · " + row.condition).font(.caption.bold())
                }
            }
            Spacer()
            if let link = row.link { Link(destination: link) { Image(systemName: "arrow.up.right") } }
        }.buttonStyle(.borderless)
    }

    private var preferences: some View {
        NavigationStack {
            Form {
                Section("Rezilla server") {
                    #if DEBUG
                    SecureField("Server URL", text: $serverURL)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button("Use hosted Rezilla beta") {
                        serverURL = "https://rezilla-api.onrender.com"
                    }
                    #endif
                    #if DEBUG || REZILLA_WEARABLES
                    SecureField("Beta access key", text: $apiAccessKey)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button("Save beta access key") {
                        let key = apiAccessKey.trimmingCharacters(in: .whitespacesAndNewlines)
                        let status = RezillaAccessKey.save(key)
                        if status == errSecSuccess {
                            apiAccessKey = key
                            notice = key.isEmpty ? "Beta access key cleared." : "Beta access key saved securely."
                        } else {
                            notice = "Could not save the beta access key (Keychain error \(status))."
                        }
                    }
                    Text("Enter the separate Rezilla beta access key from the app operator. Never enter eBay or SoldComps credentials here.")
                        .font(.footnote)
                    #else
                    LabeledContent("API", value: "Rezilla hosted service")
                    Text("Scans use Rezilla’s hosted service. Server settings and beta credentials aren’t available in this build.")
                        .font(.footnote)
                    #endif
                    #if DEBUG
                    #if targetEnvironment(simulator)
                    if serverURL.hasPrefix("http://127.0.0.1:8787") {
                        Text("Simulator uses the local Mac server at 127.0.0.1:8787. Device builds need a private HTTPS link.")
                            .font(.footnote)
                    } else {
                        Text("Use your Rezilla HTTPS link. The server handles recognition and eBay access.")
                            .font(.footnote)
                    }
                    #else
                    Text("For a phone demo, use the private phone.mjs link on the same Wi-Fi. This Debug build uses the iPhone camera; Meta glasses need a fully provisioned build.")
                        .font(.footnote)
                    #endif
                    #endif
                    #if REZILLA_WEARABLES && !DEBUG
                    Text("Wearable invited-testing build. Use only the beta access key supplied by the Rezilla operator.")
                        .font(.footnote)
                    #endif
                }
                #if REZILLA_WEARABLES
                Section("Glasses") {
                    Toggle("Enable Siri scans", isOn: $voiceCapture)
                    Text("Say “Scan a deal with Rezilla” and give the price. Each request captures one glasses photo and sends it to eBay. Connect your glasses and add the beta access key in Settings.")
                        .font(.footnote)
                    #if DEBUG
                    Button("Simulate Ray-Ban camera") {
                        run {
                            try glasses.simulate()
                            notice = "Simulated glasses ready. Tap Scan with Ray-Ban Meta to test capture."
                        }
                    }
                    PhotosPicker(selection: $mockPicture, matching: .images) {
                        Label("Choose mock scan photo", systemImage: "photo")
                    }
                    .onChange(of: mockPicture) { _, item in
                        guard let item else { return }
                        Task {
                            do {
                                guard let data = try await item.loadTransferable(type: Data.self),
                                      let image = UIImage(data: data),
                                      let small = await image.byPreparingThumbnail(ofSize: CGSize(width: 640, height: 640)),
                                      let jpeg = small.jpegData(compressionQuality: 0.85) else {
                                    throw Issue("Could not read that photo. Choose another image.")
                                }
                                try glasses.setMockCapturedImage(jpeg)
                                mockCapturePreview = small
                                notice = "Mock scan photo updated. Tap Scan with Ray-Ban Meta to test it."
                            } catch {
                                notice = error.localizedDescription
                            }
                            mockPicture = nil
                        }
                    }
                    if let mockCapturePreview {
                        Image(uiImage: mockCapturePreview).resizable().scaledToFit()
                            .frame(maxHeight: 180).clipShape(.rect(cornerRadius: 12))
                            .accessibilityLabel("Selected mock glasses capture photo")
                    }
                    Button("Preview camera stream") {
                        run {
                            try await glasses.startPreview { image in streamFrame = image }
                            streamPreviewActive = true
                        }
                    }.disabled(streamPreviewActive)
                    if let streamFrame {
                        Image(uiImage: streamFrame).resizable().scaledToFit()
                            .frame(maxHeight: 280).clipShape(.rect(cornerRadius: 12))
                            .accessibilityLabel("Ray-Ban camera stream preview")
                    }
                    if streamPreviewActive {
                        Button("Stop camera preview", role: .destructive) {
                            glasses.stopPreview()
                            streamFrame = nil
                            streamPreviewActive = false
                        }
                    }
                    #endif
                }
                #endif
                Section("Deal assumptions") {
                    field("Selling fees (%)", $fees)
                    field("Shipping & other ($)", $extras)
                    field("Minimum profit ($)", $goal)
                }
            }.navigationTitle("Settings").toolbar { Button("Done") { settings = false } }
                .onDisappear {
                    #if REZILLA_WEARABLES
                    glasses.stopPreview()
                    streamFrame = nil
                    streamPreviewActive = false
                    #endif
                }
        }
    }

    private func field(_ label: String, _ value: Binding<String>) -> some View {
        LabeledContent(label) {
            TextField("0", text: value).multilineTextAlignment(.trailing).keyboardType(.decimalPad)
        }
    }

    private func classifyCondition(_ input: String) {
        conditionTask?.cancel()
        conditionAssessment = nil
        assessedDescription = ""
        conditionUnavailableDescription = ""
        let description = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !description.isEmpty else { return }
        #if DEBUG || REZILLA_WEARABLES
        guard let endpoint = Market.conditionEndpoint(effectiveServerURL) else {
            conditionUnavailableDescription = description
            return
        }
        conditionTask = Task {
            try? await Task.sleep(for: .milliseconds(650))
            guard !Task.isCancelled else { return }
            guard let assessment = await Market.assessCondition(description, endpoint: endpoint) else {
                if !Task.isCancelled { conditionUnavailableDescription = description }
                return
            }
            guard !Task.isCancelled else { return }
            conditionAssessment = assessment
            assessedDescription = description
        }
        #else
        // Public phone builds keep defect notes on device and use the local reserve rules.
        conditionUnavailableDescription = description
        #endif
    }

    private var trimmed: String { query.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var soldURL: URL? {
        guard let name = matches.first?.title ?? rows.first?.title else { return nil }
        var url = URL(string: "https://www.ebay.com/sch/i.html")!
        url.append(queryItems: [.init(name: "_nkw", value: trimmed.isEmpty ? name : trimmed),
                                .init(name: "LH_Sold", value: "1"), .init(name: "LH_Complete", value: "1")])
        return url
    }

    private func reset() {
        rows = []
        allRows = []
        fastDecision=nil
        chosen = []
        identityConfirmed = false
        identityChoices = []
        preview = nil
        demo = false
        currentScanID = UUID().uuidString
    }

    private func run(_ operation: @escaping @MainActor () async throws -> Void) {
        guard !busy else { return }
        busy = true
        notice = ""
        Task {
            defer { busy = false }
            do { try await operation() }
            catch { notice = error.localizedDescription }
        }
    }

    #if REZILLA_WEARABLES
    private func processRequest() {
        guard scenePhase == .active, let request = requests.pending else { return }
        requests.pending = nil
        guard voiceCapture, !busy, !settings, Date().timeIntervalSince(request.created) < 15 else {
            notice = "Scan skipped. Try again with Rezilla ready."
            return
        }
        reset()
        defects = ""
        cost = request.cost
        lookup(fromGlasses: true)
    }
    #endif

    private func loadSampleDeal() {
        recentSales = ""
        demo = true
        itemCondition = "Used"
        identityConfirmed = true
        preview = nil
        notice = ""
        query = "Sony WH-1000XM4"
        cost = "45"
        rows = [9500, 11000, 12000, 13000, 1500].enumerated().map { i, price in
            Listing(id: String(i), title: i == 4 ? "Replacement ear pads" : "Sony WH-1000XM4 · Set \(i+1)",
                    condition: "Used", price: price, link: nil, thumbnail: nil)
        }
        allRows = rows
        chosen = Set(rows.prefix(4).map(\.id))
    }

    private func lookup(fromGlasses: Bool = false, item: PhotosPickerItem? = nil, capturedImage: UIImage? = nil, keepSoldPrices: Bool = false) {
        guard let endpoint = Market.searchEndpoint(effectiveServerURL) else { settings = true; return }
        let visual = fromGlasses || item != nil || capturedImage != nil
        guard visual || !trimmed.isEmpty else { return }
#if DEBUG
        NSLog("REZILLA_SCAN_START visual=%@ endpoint=%@", visual ? "yes" : "no", endpoint.host ?? "none")
#endif
        if demo { cost = "" }
        if !keepSoldPrices { recentSales = "" }
        reset()
        if visual { query = "" }
        let searchText = visual ? nil : trimmed
        run {
            var photo: Data?
            var retryPhoto: Data?
            var gtin: String?
            var ocr=[Market.FastOCRHint]()
            if visual {
                let image: UIImage?
                if let capturedImage {
                    image = capturedImage
                } else if fromGlasses {
                    #if REZILLA_WEARABLES
                    image = UIImage(data: try await glasses.snapshot())
                    #else
                    throw Issue("Glasses scanning is not included in this version.")
                    #endif
                } else if let data = try await item?.loadTransferable(type: Data.self) {
                    image = UIImage(data: data)
                } else {
                    image = nil
                }
                guard let image,
                      let localFrame = await uprightImage(image).byPreparingThumbnail(ofSize: CGSize(width: 2048, height: 2048)) else {
                    throw Issue("Could not read the photo. Try another image.")
                }
                let localObject = await Task.detached(priority:.userInitiated) { foregroundCrop(in:localFrame) }.value
                guard let small = await localObject.byPreparingThumbnail(ofSize: CGSize(width: 640, height: 640)),
                      let jpeg = await boundedJPEG(small) else {
                    throw Issue("Could not read the photo. Try another image.")
                }
                preview = small
                photo = jpeg
                gtin = barcodeGTIN(in: image)
                let ocrResult=await Task.detached(priority:.userInitiated) { ocrHints(in:localObject) }.value
                ocr=ocrResult.0
                if let labelImage=ocrResult.1 { retryPhoto=await boundedJPEG(labelImage) }
                let labels = visualLabels(in: small)
#if DEBUG
                NSLog("REZILLA_SCAN_CAPTURE bytes=%d", jpeg.count)
#endif
                if let fastAPIEndpoint=Market.fastAPIEndpoint(for:endpoint) {
                    let result=try await Market.scanFast(photo:photo,retryPhoto:retryPhoto,searchQuery:nil,ocr:ocr,visualLabels:labels,gtin:gtin,purchaseCents:cents(cost),condition:itemCondition,conditionReserveCents:conditionReserve.amount,fees:fees,shipping:extras,targetProfit:goal,endpoint:fastAPIEndpoint)
                    fastDecision=result
                    allRows=result.listingRows
                    if let name=result.title { query=name }
                    identityConfirmed=result.isConfirmed
                    if result.title == nil { notice="No solid match found." }
                    else if result.identity_level == "category" { notice="Category estimate from similar listings; low confidence." }
                    else if result.identity_level == "visual" { notice="Visual estimate from similar listings; low confidence." }
                    else if result.low_confidence { notice="\(result.comp_count) matching listings · low confidence." }
                    return
                }
            }
            if let fastAPIEndpoint=Market.fastAPIEndpoint(for:endpoint) {
                let result=try await Market.scanFast(photo:photo,retryPhoto:retryPhoto,searchQuery:searchText,ocr:ocr,visualLabels:[],gtin:gtin,purchaseCents:cents(cost),condition:itemCondition,conditionReserveCents:conditionReserve.amount,fees:fees,shipping:extras,targetProfit:goal,endpoint:fastAPIEndpoint)
                fastDecision=result
                allRows=result.listingRows
                if let name=result.title { query=name }
                identityConfirmed=result.isConfirmed
                if result.title == nil { notice="No solid match found." }
                else if result.identity_level == "category" { notice="Category estimate from similar listings; low confidence." }
                else if result.identity_level == "visual" { notice="Visual estimate from similar listings; low confidence." }
                else if result.low_confidence { notice="\(result.comp_count) matching listings · low confidence." }
                return
            }
            var scanID: String?
            if let photo {
                let check = try await Market.identify(photo: photo, gtin: gtin, endpoint: endpoint)
#if DEBUG
                NSLog("REZILLA_SCAN_IDENTIFY scanID=%@ fallback=%@", check.scanID == nil ? "none" : "yes", check.fallback ? "yes" : "no")
#endif
                guard let identifiedScanID = check.scanID else {
                    rows = []
                    allRows = []
                    identityChoices = []
                    identityConfirmed = false
                    notice = check.identitySource == "No product detected"
                        ? "No product detected. Retake the photo with the item clearly in frame."
                        : "Could not confirm the item. Try another photo or search by name."
                    return
                }
                scanID = identifiedScanID
                if ["New", "Used", "Open box", "Refurbished"].contains(check.condition) {
                    itemCondition = check.condition
                }
                if defects.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !check.visibleDefects.isEmpty {
                    defects = check.visibleDefects
                }
                notice = check.gtinMatched
                    ? "Barcode found. Checking exact eBay matches…"
                    : check.fallback
                    ? "Could not identify the item confidently. Checking eBay visual matches…"
                    : check.condition == "Unclear"
                        ? "Product detected. Condition unclear from photo; using Used comps unless you change it. Checking eBay…"
                        : "Product detected as \(check.condition.lowercased()). Checking eBay…"
            }
            var result = try await Market.search(photo: photo, query: trimmed, endpoint: endpoint, scanID: scanID)
            if visual, let detectedName = result.name, detectedName.count <= 100,
               result.identitySource == "eBay visual suggestion" || result.identitySource == "Unverified",
               let titleSearch = try? await Market.search(photo: nil, query: detectedName, endpoint: endpoint) {
                let exactTitleRows = Market.titleMatches(titleSearch.listings, query: detectedName)
                if !exactTitleRows.isEmpty {
                    var seen = Set<String>()
                    let allResults = (result.allListings + titleSearch.allListings).filter { row in
                        seen.insert(row.link?.absoluteString ?? "\(row.title)|\(row.price)").inserted
                    }
                    result = Market.ServerResult(listings: exactTitleRows, name: detectedName,
                                                 identitySource: "Search model", choices: [], sandbox: titleSearch.sandbox,
                                                 allListings: allResults)
                }
            }
#if DEBUG
            NSLog("REZILLA_SCAN_SEARCH listings=%d", result.listings.count)
#endif
            rows = result.listings
            allRows = result.allListings.isEmpty ? result.listings : result.allListings
            identityChoices = result.choices
            if visual, let name = result.name { query = name }
            let matchedSources = ["GTIN match", "Search model", "Label match", "Likely model", "Possible model", "Likely edition", "Possible vehicle"]
            let identityMatched = matchedSources.contains(result.identitySource ?? "")
            identityConfirmed = identityMatched
            if identityMatched {
                chosen = Set(rows.map(\.id))
            } else if visual {
                chosen = []
                notice = result.identitySource == "eBay visual suggestion"
                    ? "eBay found possible visual matches. Confirm the exact item with a name search before using a verdict."
                    : "Model not confirmed. Search the exact model or choose matching listings yourself."
            } else {
                chosen = Market.automaticMatches(rows, query: trimmed, condition: itemCondition)
            }
            if result.sandbox { notice = "Sandbox results are test prices." }
            if !matches.isEmpty && !result.sandbox {
                notice = "Automatically matched \(matches.count) \(itemCondition.lowercased()) listings. Check model and condition."
            }
            if matches.count < 3 && !result.sandbox && (!visual || identityMatched) {
                notice = "Too few \(itemCondition.lowercased()) matches. Try the exact model, change condition, or choose a clearer photo."
            }
        }
    }
}

private struct PhoneCamera: UIViewControllerRepresentable {
    let onCapture: (UIImage?) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(onCapture: onCapture) }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ picker: UIImagePickerController, context: Context) {}

    final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let onCapture: (UIImage?) -> Void

        init(onCapture: @escaping (UIImage?) -> Void) {
            self.onCapture = onCapture
        }

        func imagePickerController(_ picker: UIImagePickerController,
                                   didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            onCapture(info[.originalImage] as? UIImage)
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            onCapture(nil)
        }
    }
}
