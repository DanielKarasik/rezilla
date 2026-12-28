// Read the resized JPEG from stdin. No photos or recognized text are saved.
import Foundation
import Vision

let jpeg = FileHandle.standardInput.readDataToEndOfFile()
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false
do { try VNImageRequestHandler(data: jpeg, options: [:]).perform([request]) }
catch { exit(1) }
for observation in request.results ?? [] {
    if let text = observation.topCandidates(1).first, text.confidence >= 0.5 {
        print(text.string)
    }
}
