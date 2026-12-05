// Regenerate the checked-in matrix:
//   swift tools/generate_test_qr.swift > src/data/TennisTestQr.generated.h
//
// The Core Image QR filter emits one quiet-zone module around this payload.
// This generator removes exactly that deterministic one-module border and
// serializes each row MSB-first for the small Arduino renderer.

import CoreGraphics
import CoreImage
import Foundation

enum GenerationError: Error, CustomStringConvertible {
    case missingOutput
    case unexpectedExtent(CGRect)
    case invalidQuietZone
    case invalidFinder

    var description: String {
        switch self {
        case .missingOutput: return "CIQRCodeGenerator produced no output"
        case .unexpectedExtent(let extent): return "unexpected QR extent: \(extent)"
        case .invalidQuietZone: return "expected a one-module white Core Image quiet zone"
        case .invalidFinder: return "trimmed matrix does not contain the top-left finder pattern"
        }
    }
}

let url = "https://docs.waveshare.net/ESP32-S3-RLCD-4.2/"
let quietZone = 1
let filter = CIFilter(name: "CIQRCodeGenerator")!
filter.setValue(Data(url.utf8), forKey: "inputMessage")
filter.setValue("M", forKey: "inputCorrectionLevel")
guard let output = filter.outputImage else { throw GenerationError.missingOutput }
let extent = output.extent.integral
guard extent.width == extent.height, extent.width == 31 else {
    throw GenerationError.unexpectedExtent(extent)
}

let context = CIContext(options: nil)
guard let image = context.createCGImage(output, from: extent),
      let providerData = image.dataProvider?.data else {
    throw GenerationError.missingOutput
}
let pixels = providerData as Data
let bytesPerPixel = image.bitsPerPixel / 8
let bytesPerRow = image.bytesPerRow

func dark(_ x: Int, _ y: Int) -> Bool {
    let offset = y * bytesPerRow + x * bytesPerPixel
    return pixels[offset] < 128
}

// Core Image's output is exactly one white module larger on every side.
for edge in 0..<Int(extent.width) {
    guard !dark(edge, 0), !dark(edge, Int(extent.height) - 1),
          !dark(0, edge), !dark(Int(extent.width) - 1, edge) else {
        throw GenerationError.invalidQuietZone
    }
}
let modules = Int(extent.width) - quietZone * 2
guard modules == 29 else { throw GenerationError.unexpectedExtent(extent) }

func trimmedDark(_ x: Int, _ y: Int) -> Bool {
    dark(x + quietZone, y + quietZone)
}

// Check the known finder shape before serializing so an accidental crop or
// orientation change cannot silently produce a different header.
let finder = [
    "1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111",
]
for y in 0..<7 {
    for x in 0..<7 {
        guard trimmedDark(x, y) == (Array(finder[y].utf8)[x] == 49) else {
            throw GenerationError.invalidFinder
        }
    }
}

func byteLiteral(_ byte: UInt8) -> String {
    String(format: "0x%02X", byte)
}

print("#pragma once")
print("#include <stdint.h>")
print("")
print("namespace tennis_qr {")
print("constexpr char kUrl[] = \"\(url)\";")
print("constexpr uint8_t kModules = \(modules);")
print("constexpr uint8_t kRows[kModules][(kModules + 7) / 8] = {")
for y in 0..<modules {
    var row = [UInt8](repeating: 0, count: (modules + 7) / 8)
    for x in 0..<modules where trimmedDark(x, y) {
        row[x / 8] |= UInt8(1 << (7 - (x % 8)))
    }
    print("    { \(row.map(byteLiteral).joined(separator: ", ")) },")
}
print("};")
print("}  // namespace tennis_qr")
