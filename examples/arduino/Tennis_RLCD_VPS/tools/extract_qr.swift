// Convert one trusted QR-code screenshot on stdin into the compact frame used
// by Tennis_RLCD_VPS.  This program deliberately never writes the decoded
// value to disk or diagnostics.
//
// Usage:
//   swift tools/extract_qr.swift [ttl_ms] < screenshot.png > qr.frame

import CoreGraphics
import CoreImage
import Darwin
import Foundation
import ImageIO
import Vision

private let maxInputBytes = 4 * 1024 * 1024
private let maxRasterPixels: Int64 = 32_000_000
private let defaultTTL = 45_000
private let minimumTTL = 1_000
private let maximumTTL = 60_000

private enum ExtractError: Error, CustomStringConvertible {
    case invalidArguments
    case inputTooLarge
    case invalidImage
    case rasterTooLarge
    case expectedOneQR(Int)
    case missingPayload
    case renderFailed
    case invalidQuietZone
    case unsupportedModuleCount(Int)
    case invalidFinder
    case roundTripFailed

    var description: String {
        switch self {
        case .invalidArguments: return "invalid ttl argument"
        case .inputTooLarge: return "input exceeds 4 MiB limit"
        case .invalidImage: return "stdin is not a supported image"
        case .rasterTooLarge: return "decoded image exceeds raster limit"
        case .expectedOneQR(let count): return "expected exactly one QR code (found \(count))"
        case .missingPayload: return "QR code has no text payload"
        case .renderFailed: return "could not render QR code"
        case .invalidQuietZone: return "generated QR has no removable quiet zone"
        case .unsupportedModuleCount(let count): return "unsupported QR module count \(count)"
        case .invalidFinder: return "generated QR finder pattern is invalid"
        case .roundTripFailed: return "generated QR failed identity verification"
        }
    }
}

private func ttlFromArguments() throws -> Int {
    let arguments = Array(CommandLine.arguments.dropFirst())
    guard arguments.count <= 1 else { throw ExtractError.invalidArguments }
    guard let argument = arguments.first else { return defaultTTL }
    guard let value = Int(argument) else { throw ExtractError.invalidArguments }
    return min(max(value, minimumTTL), maximumTTL)
}

private func readInput() throws -> Data {
    let data = FileHandle.standardInput.readData(ofLength: maxInputBytes + 1)
    guard !data.isEmpty else { throw ExtractError.invalidImage }
    guard data.count <= maxInputBytes else { throw ExtractError.inputTooLarge }
    return data
}

private func loadImage(_ data: Data) throws -> (CGImage, CGImagePropertyOrientation) {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
        throw ExtractError.invalidImage
    }

    let pixels = Int64(image.width) * Int64(image.height)
    guard image.width > 0, image.height > 0, pixels <= maxRasterPixels else {
        throw ExtractError.rasterTooLarge
    }

    let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any]
    let rawOrientation = (properties?[kCGImagePropertyOrientation] as? NSNumber)?.uint32Value ?? 1
    return (image, CGImagePropertyOrientation(rawValue: rawOrientation) ?? .up)
}

private func decodeOneQR(_ image: CGImage, orientation: CGImagePropertyOrientation) throws -> String {
    let request = VNDetectBarcodesRequest()
    request.symbologies = [.qr]
    try VNImageRequestHandler(cgImage: image, orientation: orientation).perform([request])
    let results = request.results ?? []
    guard results.count == 1 else { throw ExtractError.expectedOneQR(results.count) }
    guard let payload = results[0].payloadStringValue, !payload.isEmpty else {
        throw ExtractError.missingPayload
    }
    return payload
}

private func darkPixels(_ image: CGImage) throws -> [[Bool]] {
    guard let providerData = image.dataProvider?.data else { throw ExtractError.renderFailed }
    let pixels = providerData as Data
    let bytesPerPixel = image.bitsPerPixel / 8
    guard bytesPerPixel > 0 else { throw ExtractError.renderFailed }

    return (0..<image.height).map { y in
        (0..<image.width).map { x in
            let offset = y * image.bytesPerRow + x * bytesPerPixel
            return pixels[offset] < 128
        }
    }
}

private func isAllWhiteBorder(_ pixels: [[Bool]], inset: Int) -> Bool {
    let end = pixels.count - inset - 1
    guard inset < end else { return false }
    for index in inset...end {
        if pixels[inset][index] || pixels[end][index] || pixels[index][inset] || pixels[index][end] {
            return false
        }
    }
    return true
}

private func isFinder(_ matrix: [[Bool]], originX: Int, originY: Int) -> Bool {
    let finder = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
    for y in 0..<7 {
        let expected = Array(finder[y].utf8)
        for x in 0..<7 where matrix[originY + y][originX + x] != (expected[x] == 49) {
            return false
        }
    }
    return true
}

private func extractMatrix(from image: CIImage) throws -> [[Bool]] {
    let extent = image.extent.integral
    guard extent.width > 0, extent.width == extent.height,
          let rendered = CIContext(options: nil).createCGImage(image, from: extent) else {
        throw ExtractError.renderFailed
    }
    let pixels = try darkPixels(rendered)
    var quietZone = 0
    while isAllWhiteBorder(pixels, inset: quietZone) { quietZone += 1 }
    guard quietZone > 0 else { throw ExtractError.invalidQuietZone }

    let modules = pixels.count - quietZone * 2
    guard (21...69).contains(modules), modules % 4 == 1 else {
        throw ExtractError.unsupportedModuleCount(modules)
    }
    let matrix = (0..<modules).map { y in
        Array(pixels[y + quietZone][quietZone..<(quietZone + modules)])
    }

    guard isFinder(matrix, originX: 0, originY: 0),
          isFinder(matrix, originX: modules - 7, originY: 0),
          isFinder(matrix, originX: 0, originY: modules - 7) else {
        throw ExtractError.invalidFinder
    }
    return matrix
}

private func verifyRenderedPayload(_ image: CIImage, equals expected: String) throws {
    // CIDetector is intentionally distinct from the Vision decoder used for
    // stdin.  This catches an accidental crop, threshold, or packing change.
    guard let detector = CIDetector(
        ofType: CIDetectorTypeQRCode,
        context: CIContext(options: nil),
        options: [CIDetectorAccuracy: CIDetectorAccuracyHigh]
    ) else { throw ExtractError.renderFailed }
    let features = detector.features(in: image)
    guard features.count == 1,
          let feature = features[0] as? CIQRCodeFeature,
          feature.messageString == expected else {
        throw ExtractError.roundTripFailed
    }
}

private func encodeFrame(matrix: [[Bool]], ttl: Int) -> Data {
    let modules = matrix.count
    let bytesPerRow = (modules + 7) / 8
    var frame = Data("TENNIS_QR \(modules) \(ttl)\n".utf8)
    frame.reserveCapacity(frame.count + modules * bytesPerRow)
    for row in matrix {
        for byteIndex in 0..<bytesPerRow {
            var byte: UInt8 = 0
            for bit in 0..<8 {
                let x = byteIndex * 8 + bit
                if x < modules, row[x] { byte |= UInt8(1 << (7 - bit)) }
            }
            frame.append(byte)
        }
    }
    return frame
}

do {
    let ttl = try ttlFromArguments()
    let (screenshot, orientation) = try loadImage(try readInput())
    let payload = try decodeOneQR(screenshot, orientation: orientation)

    let generator = CIFilter(name: "CIQRCodeGenerator")!
    generator.setValue(Data(payload.utf8), forKey: "inputMessage")
    generator.setValue("M", forKey: "inputCorrectionLevel")
    guard let rendered = generator.outputImage else { throw ExtractError.renderFailed }

    try verifyRenderedPayload(rendered, equals: payload)
    let matrix = try extractMatrix(from: rendered)
    FileHandle.standardOutput.write(encodeFrame(matrix: matrix, ttl: ttl))
} catch {
    let diagnostic = (error as? ExtractError)?.description ?? "internal QR processing error"
    FileHandle.standardError.write(Data("error: \(diagnostic)\n".utf8))
    exit(1)
}
