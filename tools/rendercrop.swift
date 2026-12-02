// Render cropped PDF regions described by a JSON spec.
// Usage: rendercrop <pdf> <spec.json> <outDir> [dpi]
// spec: [{"name":"fig_x","page":47,"x":0.06,"y":0.61,"w":0.88,"h":0.26}, ...]
// x/y are normalized from the top-left of the page.
import Foundation
import PDFKit
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

let args = CommandLine.arguments
guard args.count >= 4 else {
    FileHandle.standardError.write("usage: rendercrop <pdf> <spec.json> <outDir> [dpi]\n".data(using: .utf8)!)
    exit(1)
}
let pdfPath = args[1], specPath = args[2], outDir = args[3]
let dpi = args.count > 4 ? (Double(args[4]) ?? 160) : 160
guard let doc = PDFDocument(url: URL(fileURLWithPath: pdfPath)) else { exit(1) }
let specData = try Data(contentsOf: URL(fileURLWithPath: specPath))
guard let specs = try JSONSerialization.jsonObject(with: specData) as? [[String: Any]] else { exit(1) }
try FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)
let scale = dpi / 72.0
for spec in specs {
    guard let name = spec["name"] as? String,
          let pageNo = spec["page"] as? Int,
          let x = spec["x"] as? Double, let y = spec["y"] as? Double,
          let w = spec["w"] as? Double, let h = spec["h"] as? Double,
          let page = doc.page(at: pageNo - 1) else { continue }
    let b = page.bounds(for: .mediaBox)
    let cropX = x * b.width, cropW = w * b.width
    let cropY = (1.0 - y - h) * b.height, cropH = h * b.height
    let pxW = Int((cropW * scale).rounded()), pxH = Int((cropH * scale).rounded())
    guard pxW > 0, pxH > 0,
          let ctx = CGContext(data: nil, width: pxW, height: pxH, bitsPerComponent: 8,
                              bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { continue }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: pxW, height: pxH))
    ctx.scaleBy(x: scale, y: scale)
    ctx.translateBy(x: -cropX, y: -cropY)
    page.draw(with: .mediaBox, to: ctx)
    guard let image = ctx.makeImage() else { continue }
    var rect = CGRect(x: 0, y: 0, width: pxW, height: pxH)
    guard let cropped = image.cropping(to: rect) else { continue }
    rect = .zero
    let url = URL(fileURLWithPath: "\(outDir)/\(name).jpg")
    guard let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.jpeg.identifier as CFString, 1, nil) else { continue }
    CGImageDestinationAddImage(dest, cropped, [kCGImageDestinationLossyCompressionQuality: 0.8] as CFDictionary)
    CGImageDestinationFinalize(dest)
    print("wrote \(name).jpg \(pxW)x\(pxH)")
}
