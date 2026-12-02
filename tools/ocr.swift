// OCR a scanned PDF using macOS Vision (supports Chinese).
// Usage: ocr <pdf> <outDir> <firstPage> <lastPage> [dpi]
// Outputs page_XXX.txt (plain reading-order text) and page_XXX.json (lines with boxes).
import Foundation
import PDFKit
import Vision
import CoreGraphics

func fail(_ msg: String) -> Never {
    FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
    exit(1)
}

let args = CommandLine.arguments
guard args.count >= 5 else {
    fail("usage: ocr <pdf> <outDir> <firstPage> <lastPage> [dpi]")
}
let pdfPath = args[1]
let outDir = args[2]
let firstPage = Int(args[3]) ?? 1
let lastPage = Int(args[4]) ?? firstPage
let dpi = args.count > 5 ? (Double(args[5]) ?? 200) : 200

guard let doc = PDFDocument(url: URL(fileURLWithPath: pdfPath)) else {
    fail("cannot open PDF: \(pdfPath)")
}
let pageCount = doc.pageCount
let start = max(1, firstPage)
let end = min(lastPage, pageCount)
guard start <= end else { fail("bad page range") }

try FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)

let scale = dpi / 72.0
let fm = FileManager.default

for pageNumber in start...end {
    guard let page = doc.page(at: pageNumber - 1) else { continue }
    let bounds = page.bounds(for: .mediaBox)
    let pixelW = Int((bounds.width * scale).rounded())
    let pixelH = Int((bounds.height * scale).rounded())
    guard pixelW > 0, pixelH > 0,
          let ctx = CGContext(data: nil,
                              width: pixelW,
                              height: pixelH,
                              bitsPerComponent: 8,
                              bytesPerRow: 0,
                              space: CGColorSpaceCreateDeviceRGB(),
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
        FileHandle.standardError.write("skip page \(pageNumber): no context\n".data(using: .utf8)!)
        continue
    }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: pixelW, height: pixelH))
    ctx.scaleBy(x: scale, y: scale)
    page.draw(with: .mediaBox, to: ctx)
    guard let image = ctx.makeImage() else { continue }

    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["zh-Hans", "en-US"]
    request.usesLanguageCorrection = true
    let handler = VNImageRequestHandler(cgImage: image, options: [:])
    do {
        try handler.perform([request])
    } catch {
        FileHandle.standardError.write("OCR failed page \(pageNumber): \(error)\n".data(using: .utf8)!)
        continue
    }

    let observations: [(text: String, box: CGRect)] = (request.results ?? []).compactMap { obs in
        guard let candidate = obs.topCandidates(1).first else { return nil }
        return (candidate.string, obs.boundingBox)
    }
    // Vision boxes: origin bottom-left, normalized. Sort top-to-bottom, then left-to-right.
    let sorted = observations.sorted { a, b in
        if abs(a.box.midY - b.box.midY) > 0.006 { return a.box.midY > b.box.midY }
        return a.box.minX < b.box.minX
    }

    let text = sorted.map { $0.text }.joined(separator: "\n") + "\n"
    let pad = String(format: "%03d", pageNumber)
    try text.write(toFile: "\(outDir)/page_\(pad).txt", atomically: true, encoding: .utf8)

    var lines: [[String: Any]] = []
    for item in sorted {
        lines.append([
            "text": item.text,
            "x": Double(item.box.minX),
            "y": Double(1.0 - item.box.maxY),
            "w": Double(item.box.width),
            "h": Double(item.box.height),
        ])
    }
    let json: [String: Any] = [
        "page": pageNumber,
        "width": pixelW,
        "height": pixelH,
        "lines": lines,
    ]
    let jsonData = try JSONSerialization.data(withJSONObject: json, options: [.sortedKeys])
    try jsonData.write(to: URL(fileURLWithPath: "\(outDir)/page_\(pad).json"))

    if pageNumber % 10 == 0 || pageNumber == end {
        print("done page \(pageNumber)/\(end)")
        fflush(stdout)
    }
}
