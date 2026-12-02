// Render PDF pages to JPEG/PNG for visual inspection.
// Usage: render <pdf> <outDir> <firstPage> <lastPage> [dpi] [format]
import Foundation
import PDFKit
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

let args = CommandLine.arguments
guard args.count >= 5 else {
    FileHandle.standardError.write("usage: render <pdf> <outDir> <first> <last> [dpi] [jpg|png]\n".data(using: .utf8)!)
    exit(1)
}
let pdfPath = args[1]
let outDir = args[2]
let first = Int(args[3]) ?? 1
let last = Int(args[4]) ?? first
let dpi = args.count > 5 ? (Double(args[5]) ?? 150) : 150
let format = (args.count > 6 ? args[6] : "jpg").lowercased()

guard let doc = PDFDocument(url: URL(fileURLWithPath: pdfPath)) else {
    FileHandle.standardError.write("cannot open PDF\n".data(using: .utf8)!)
    exit(1)
}
try FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)
let scale = dpi / 72.0
for pageNo in max(1, first)...min(last, doc.pageCount) {
    guard let page = doc.page(at: pageNo - 1) else { continue }
    let b = page.bounds(for: .mediaBox)
    let w = Int((b.width * scale).rounded()), h = Int((b.height * scale).rounded())
    guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                              space: CGColorSpaceCreateDeviceRGB(),
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { continue }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
    ctx.scaleBy(x: scale, y: scale)
    page.draw(with: .mediaBox, to: ctx)
    guard let image = ctx.makeImage() else { continue }
    let ext = format == "png" ? "png" : "jpg"
    let url = URL(fileURLWithPath: String(format: "%@/page_%03d.%@", outDir, pageNo, ext))
    let type: UTType = format == "png" ? .png : .jpeg
    guard let dest = CGImageDestinationCreateWithURL(url as CFURL, type.identifier as CFString, 1, nil) else { continue }
    let props: [CFString: Any] = format == "png" ? [:] : [kCGImageDestinationLossyCompressionQuality: 0.72]
    CGImageDestinationAddImage(dest, image, props as CFDictionary)
    CGImageDestinationFinalize(dest)
}
