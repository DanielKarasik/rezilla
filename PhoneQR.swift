import Foundation
import CoreImage
import AppKit

let path = CommandLine.arguments[1]
let message = try Data(contentsOf: URL(fileURLWithPath: path))
let filter = CIFilter(name: "CIQRCodeGenerator")!
filter.setValue(message, forKey: "inputMessage")
filter.setValue("M", forKey: "inputCorrectionLevel")
let code = filter.outputImage!
let padded = code.extent.insetBy(dx: -4, dy: -4)
let output = code.composited(over: CIImage(color: .white).cropped(to: padded))
    .transformed(by: CGAffineTransform(scaleX: 12, y: 12))
let image = CIContext(options: [.useSoftwareRenderer: true]).createCGImage(output, from: output.extent)!
let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:])!
try png.write(to: URL(fileURLWithPath: path + ".png"))
let detector = CIDetector(ofType: CIDetectorTypeQRCode, context: nil,
                          options: [CIDetectorAccuracy: CIDetectorAccuracyHigh])
let decoded = detector?.features(in: CIImage(data: png)!).first as? CIQRCodeFeature
guard decoded?.messageString == String(data: message, encoding: .utf8) else {
    throw NSError(domain: "Rezilla QR verification", code: 1)
}
print("QR code verified")
