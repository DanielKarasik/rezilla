# Rezilla for iPhone

Look at one item, enter its price, and scan with the iPhone camera or choose a photo. Rezilla sends a resized item photo and local OCR hints to its FastAPI scan route. When the label needs a closer read, it can also send one small label crop. The route searches eBay and only prices a directly supported identity. A separate wearable target adds Meta Ray-Ban capture for invited testing.

## First run

1. Install full Xcode and open **Rezilla.xcodeproj**. Choose the shared **RezillaPhone** scheme for phone-only development; this target uses the existing public bundle ID, does not link Meta's SDK, and has no wearable entitlements. Use an iPhone running iOS 17.2 or later. The separate **Rezilla** scheme is the wearable build and still needs Meta Developer Center setup before real glasses can connect.
2. Run and choose **Try a sample deal**. With the default costs the four fictional headphones have a $115 median, $103.50 estimated sale, $15.53 fee, $8 other costs and $45 purchase. Estimated profit is $34.97. Change the purchase to $60 to see Pass. Tap **New** before scanning another item.
3. For hosted testing, use the Rezilla HTTPS URL and operator beta access key under **Settings → Rezilla server**. This pasted-key flow is only for development/testing; Task 21c must replace it with public-safe per-install/user access before App Store release. The server needs eBay production keys with Browse access. Use a publicly trusted HTTPS certificate for distribution. Native scan routing tries a typed query, barcode or strong OCR label evidence when available, then uses eBay image search as needed; the strict identity gate controls whether listings can be priced.
4. Test a specific model using **Search**, then try **Use photo**. These work independently of glasses registration. Avoid photos containing bystanders or personal details. The app keeps the scan in memory and sends the image to eBay. Clearing the app's results does not delete data held by eBay.
5. For the wearable test build only, configure its Meta Developer Center App ID, client token, signing capabilities and callback before using **Connect glasses**. The current Meta settings are placeholders. This is separate from building or running the phone target.

### Simulate glasses without hardware

The iPhone target uses the iPhone camera and photo picker directly. The wearable target's Debug scheme also has a Meta MockDeviceKit flow: open **Settings → Glasses → Simulate Ray-Ban camera** and tap **Preview camera stream**. This displays the prerecorded sample MP4 through the mock camera stream. Use **Choose mock scan photo** to replace the still photo returned by **Scan with Ray-Ban Meta**. To open the preview automatically, add `--mock-live` under **Product → Scheme → Edit Scheme → Run → Arguments Passed On Launch**. The default mock video and photo come from Meta's [CameraAccess sample](https://github.com/meta/meta-wearables-dat-ios/tree/main/samples/CameraAccess/CameraAccess/TestResources). This tests the wearable app's capture code, not real glasses registration or wireless transport.

## Reading a deal

The iPhone automatically selects listings when at least three prices agree on a model code and category. Vehicles, ambiguous models and products without a clear code need manual review. Check model, condition, missing parts and shipping. Adjust the selection as needed. Enter a shorter model name in the search box to refine the sold listings link. A photo search can return visually similar but unrelated products.

The native FastAPI scan uses condition-matched SoldComps.io sales only when the provider key is set and the provider feature flag is enabled; otherwise it uses active eBay asks. One or two matching results still produce a provisional Yes/No marked low confidence. Sold comps are shown separately from active eBay listings, with their sample count and source. Choose the condition of the item you plan to buy; used is the default, and results are not mixed across conditions. The SoldComps cache serves recent results for up to 14 days with reduced confidence after day 7. The optional active-listing cost gate is disabled by default until its false-negative rate is checked against a representative sold-data holdout. The browser-only Node route still uses active asks and manually entered sold prices. Adjust the assumed 15% fee, $8 shipping and other expenses, and $20 minimum profit in Settings. Photo recognition can suggest condition only from visible evidence; photos cannot confirm hidden damage or working order. Include packaging, repairs, fixed fees and purchase taxes in your costs.

Rezilla only shows a buy verdict after it has a model-level match. It samples up to 100 active listings and asks you to choose a storage or hardware version when several versions have enough comparable listings. Broad categories and unresolved model choices need a more specific search or a label photo first. Active asks are not sold prices; the browser can use three or more manually entered recent sales. Listing drafts can be prepared from a confirmed match and reviewed before continuing to eBay. Rezilla does not publish listings directly yet.

## Local checks

Run `node --test Tests/*.test.mjs` for browser, recognition and server coverage. Run `swiftc Rezilla/FastEstimate.swift Tests/FastEstimateMain.swift -o /tmp/rezilla-fast-estimate-check && /tmp/rezilla-fast-estimate-check` for native estimate parity and gate-skip checks. Run `swiftc Rezilla/AccessKeyStore.swift Rezilla/TransportPolicy.swift Tests/TransportPolicyMain.swift -o /tmp/rezilla-transport-policy-check && /tmp/rezilla-transport-policy-check` for hosted-origin, redirect, status-message and Keychain lifecycle checks. `Tests/main.swift` still covers broader market helpers and requires an iOS-capable build because `Market.swift` imports UIKit.

### Xcode build

The shared **RezillaPhone** scheme builds the public phone target. The shared **Rezilla** scheme builds the wearable target and resolves Meta DAT. Build both for Simulator:

```sh
xcodebuild -project Rezilla.xcodeproj -scheme RezillaPhone -destination 'generic/platform=iOS Simulator' -derivedDataPath /tmp/rezilla-phone-derived build CODE_SIGNING_ALLOWED=NO
xcodebuild -project Rezilla.xcodeproj -scheme Rezilla -destination 'generic/platform=iOS Simulator' -derivedDataPath /tmp/rezilla-wearable-derived build CODE_SIGNING_ALLOWED=NO
```

The phone target does not need Meta's Hotspot, Wi-Fi Information, or Wi-Fi Aware entitlements. A physical wearable build needs an Apple team that supports the required capabilities and the corresponding Meta Developer Center configuration.

## Browser version without Xcode

Run `node server.mjs` with Node 22.19 or newer, then open http://127.0.0.1:8787/. The app uses Apple Vision barcode/OCR preprocessing and eBay visual and keyword search; it does not download or run a large language model. **Try example** works offline. For live matching, put your [eBay production keys](https://developer.ebay.com/my/keys) with Browse access in the ignored project file `.env`. Fill in `EBAY_APP_ID=` and `EBAY_CERT_ID=` on separate lines. The server reads the file on each search. Never share this file.

For phone testing, stop the local server and run `node server.mjs --phone` on a trusted private Wi-Fi network. Open the printed LAN URL in Safari on the same network. Keep the URL private. This mode uses unencrypted HTTP between the phone and Mac and anyone with the URL on the network can use your search quota. Stop with Control-C when done.

Choose a photo or search by model. eBay visual search suggests possible matches, and Apple Vision OCR/barcode hints help narrow them. If results are unclear, Rezilla keeps the item unconfirmed rather than inventing an identity. The eBay results list follows the selected condition; pricing uses its separately filtered comparables. Enter your buy price to get a verdict. The browser uses the phone's photo picker and does not control glasses. Run `node --test Tests/server.test.mjs` for mock API checks.

### Browser product matching

On macOS, build the optional Apple Vision label reader from the project root with `swiftc Recognize.swift -o .rezilla-ocr`. Rezilla sends the resized photo to eBay as before and processes label text locally. If Vision is unavailable, times out or cannot read the label, matching falls back to eBay titles and categories. Only codes that appear in listings count as label matches. Recognized text is never sent separately or stored.

“Likely model” means listing titles suggest a model. “Category only” means the model is unverified. Confirm the model, trim, capacity and condition before relying on estimates. Run `node --test Tests/*.test.mjs` for browser, recognition and API tests.

### Voice, sales and history

- Browser voice input can enter the buy price or a defect description. The app shows verdicts on screen without speaking them. The last 30 estimates are stored in this browser without photos. Edits update the same entry. **Recheck** runs a fresh name search using the prior buy price. **Clear history** removes the local records.
- **Use recent sales** accepts three or more space-separated USD sale prices from the last 90 days. Their median replaces the normal pricing source. Clear the field to go back. For the optional sell-through calculation, enter matching sold and unsold ended listing counts for the same period. The app divides sold by all ended listings. This describes the sample, not a guaranteed time to sell. [eBay Product Research](https://export.ebay.com/en/services-tools/product-research/) can help find data. Native FastAPI scans can fetch SoldComps.io data only when the backend key is configured and the provider feature flag is enabled; the browser route still supports manual sold prices.
- On a signed iPhone build, connect the glasses, finish a manual scan to approve permissions, then enable **Settings → Enable Siri scans**. Say “Scan a deal with Rezilla” and give the price when asked. Keep the iPhone unlocked and the app ready. Each request opens Rezilla and sends one photo to eBay. Siri and glasses capture still require device validation.

### Separate iPhone test server

On trusted private Wi-Fi, run `node phone.mjs` in a second terminal. This leaves the desktop server running and listens on one private IPv4 interface at port 8788. To choose an interface, pass its private IPv4 address. The terminal prints a temporary file path. Use `swift PhoneQR.swift PATH` and `open PATH.png`, substituting that path for PATH. Scan the QR code from your iPhone on the same network. The link grants search access and uses unencrypted HTTP. Keep it private. Stop the phone server with Control-C. Restarting rotates the link.

### Recognition and condition

Apple Vision runs on the iPhone for barcode, text extraction and label cropping; Rezilla sends a resized image and optional retry crop with OCR line hints to FastAPI. The backend filters and reconciles eBay visual matches and listing titles. Ambiguous results stay unconfirmed and cannot produce a buy verdict. User-entered defects use a small deterministic rule set on the phone; Rezilla does not run a local or cloud LLM.

For native FastAPI scans, SoldComps is disabled by default. Adding `COPILOT_SOLD_COMPS_API_KEY` alone does not enable provider calls; `COPILOT_SOLD_COMPS_ENABLED` must also be true. Do not enable it in hosted beta until Task 20b's durable monthly budget is in place. Keep the key on the backend; never put it in the iOS app or commit it. When enabled, the server requests up to 20 recent US sales and uses a schema-versioned cache: fresh for seven days, confidence-decayed through day 14, with explicit empty results cached for at most 24 hours. Provider errors fall back to active eBay asks with low confidence. `COPILOT_ACTIVE_TO_SOLD_FACTOR` defaults to `0.80`. `COPILOT_ACTIVE_GATE_ENABLED` defaults to `false`; keep it off until a representative sold-labeled holdout validates the early-exit false-negative rate. Cache single-flight is process-local, so use one worker until shared Redis locking is added. The app attributes displayed sale data to SoldComps.io as required by its terms.

### Live camera and spoken prices

**Start live scan** runs on localhost or a trusted HTTPS origin. After camera permission, hold the item steady for about two seconds. The browser compares small preview frames locally, sends one resized snapshot through the ordinary photo search, then stops the camera. **Stop camera** or leaving the page cancels capture. Starting a new live scan after a result clears the previous buy price.

**Say price** uses browser speech recognition where available. Your browser may process audio through its speech service. Otherwise the button opens a text keyboard so you can use system dictation, then tap Done. Try “forty five dollars” or “twenty dollars and fifty cents.” Check the displayed amount before buying.

The default phone link uses HTTP. Use **Take photo** and keyboard dictation there. To enable live camera access on iPhone, the phone must trust the server's HTTPS certificate for the Mac's LAN IP. With a matching certificate, set REZILLA_TLS_CERT and REZILLA_TLS_KEY to the PEM file paths in the shell environment before launching phone.mjs. Use the new HTTPS QR link. The HTTPS and HTTP sites have separate browser histories.

### Hosted Ray-Ban beta

Connect the repository to Render as a Blueprint using `render.yaml`. The Blueprint creates the existing Node service and a separate FastAPI service for native/Ray-Ban scans. Add `EBAY_APP_ID` and `EBAY_CERT_ID` to the `rezilla` service's Render environment; the Blueprint passes them internally to `rezilla-api` as `COPILOT_EBAY_CLIENT_ID` and `COPILOT_EBAY_CLIENT_SECRET`. Never put them in the app or repository. Render generates `COPILOT_API_ACCESS_KEY`; enter that separate beta access key in Rezilla Settings. The app stores it in Keychain and sends it only to FastAPI. Share the beta access key only with invited testers.

The FastAPI beta allows 10 scan attempts per minute and 40 per UTC day per running process. These counters reset when the free instance restarts, so this is an invited beta limit, not a durable production budget. `COPILOT_SOLD_COMPS_ENABLED` is false in the Blueprint and no SoldComps key is configured; valuation uses active eBay asks until durable monthly provider-budget controls are added. The health endpoint is public and does not require the beta key. Render's free service can sleep and take about a minute to wake.

The native iPhone app stores up to 30 estimate summaries on the device. It saves the item title, buy price, verdict, profit, and date. It does not save scan photos. Open **Recent scans** to review or recheck an item. Clearing history asks for confirmation.
