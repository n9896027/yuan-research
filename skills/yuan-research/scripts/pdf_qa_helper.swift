import Foundation
import PDFKit
import AppKit

// Usage:
//   swift pdf_qa_helper.swift probe <probe.pdf>
//   swift pdf_qa_helper.swift render <final.pdf> <out_dir>

let args = CommandLine.arguments
guard args.count >= 3 else {
    fputs("Usage: swift pdf_qa_helper.swift <probe|render> <pdf_path> [out_dir]\n", stderr)
    exit(1)
}

let mode = args[1]
let pdfURL = URL(fileURLWithPath: args[2])
guard let doc = PDFDocument(url: pdfURL) else {
    fputs("ERROR: Failed to open PDF at \(pdfURL.path)\n", stderr)
    exit(1)
}

if mode == "probe" {
    var tocMap: [String: Int] = [:]
    let prefix = "https://yuan-toc-probe.invalid/"
    for i in 0..<doc.pageCount {
        guard let page = doc.page(at: i) else { continue }
        for annot in page.annotations {
            if let u = annot.url?.absoluteString, u.hasPrefix(prefix) {
                let key = String(u.dropFirst(prefix.count))
                if tocMap[key] == nil {
                    tocMap[key] = i + 1
                }
            }
        }
    }
    let result: [String: Any] = [
        "pageCount": doc.pageCount,
        "tocPages": tocMap
    ]
    let data = try! JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
    print(String(data: data, encoding: .utf8)!)
    exit(0)
}

if mode == "render" {
    guard args.count >= 4 else {
        fputs("ERROR: render mode requires <out_dir>\n", stderr)
        exit(1)
    }
    let outDir = URL(fileURLWithPath: args[3])
    let pagesDir = outDir.appendingPathComponent("pages")
    try! FileManager.default.createDirectory(at: pagesDir, withIntermediateDirectories: true)

    var pageImages: [NSImage] = []
    var nearBlankPages: [Int] = []
    let targetWidth: CGFloat = 900.0

    for i in 0..<doc.pageCount {
        guard let page = doc.page(at: i) else { continue }
        let bounds = page.bounds(for: .mediaBox)
        let scale = targetWidth / max(bounds.width, 1.0)
        let pxW = Int(bounds.width * scale)
        let pxH = Int(bounds.height * scale)

        let rep = NSBitmapImageRep(
            bitmapDataPlanes: nil,
            pixelsWide: pxW,
            pixelsHigh: pxH,
            bitsPerSample: 8,
            samplesPerPixel: 4,
            hasAlpha: true,
            isPlanar: false,
            colorSpaceName: .deviceRGB,
            bytesPerRow: 0,
            bitsPerPixel: 0
        )!

        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
        if let cg = NSGraphicsContext.current?.cgContext {
            cg.setFillColor(NSColor.white.cgColor)
            cg.fill(CGRect(x: 0, y: 0, width: CGFloat(pxW), height: CGFloat(pxH)))
            cg.scaleBy(x: scale, y: scale)
            page.draw(with: .mediaBox, to: cg)
        }
        NSGraphicsContext.restoreGraphicsState()

        // Sample pixel variance to detect accidental nearly-empty overflow pages
        if let ptr = rep.bitmapData {
            let bpr = rep.bytesPerRow
            var nonPaperCount = 0
            var totalSamples = 0
            let r0 = Int(ptr[20 * bpr + 20 * 4])
            let g0 = Int(ptr[20 * bpr + 20 * 4 + 1])
            let b0 = Int(ptr[20 * bpr + 20 * 4 + 2])
            for sy in stride(from: 30, to: pxH - 30, by: 12) {
                for sx in stride(from: 30, to: pxW - 30, by: 12) {
                    totalSamples += 1
                    let off = sy * bpr + sx * 4
                    let dr = abs(Int(ptr[off]) - r0)
                    let dg = abs(Int(ptr[off + 1]) - g0)
                    let db = abs(Int(ptr[off + 2]) - b0)
                    if dr + dg + db > 28 {
                        nonPaperCount += 1
                    }
                }
            }
            let inkRatio = Double(nonPaperCount) / Double(max(totalSamples, 1))
            if inkRatio < 0.008 {
                nearBlankPages.append(i + 1)
            }
        }

        let pngData = rep.representation(using: .png, properties: [:])!
        let pageFile = pagesDir.appendingPathComponent(String(format: "page-%02d.png", i + 1))
        try! pngData.write(to: pageFile)

        let img = NSImage(size: NSSize(width: pxW, height: pxH))
        img.addRepresentation(rep)
        pageImages.append(img)
    }

    // Build Contact Sheet PNG (up to 3 columns)
    let cols = min(3, max(1, pageImages.count))
    let rows = Int(ceil(Double(pageImages.count) / Double(cols)))
    let thumbW: CGFloat = 420.0
    let firstAspect = pageImages.first.map { $0.size.height / $0.size.width } ?? 1.414
    let thumbH: CGFloat = round(thumbW * firstAspect)
    let pad: CGFloat = 20.0
    let labelH: CGFloat = 22.0
    let sheetW = Int(CGFloat(cols) * thumbW + CGFloat(cols + 1) * pad)
    let sheetH = Int(CGFloat(rows) * (thumbH + labelH) + CGFloat(rows + 1) * pad)

    let sheetRep = NSBitmapImageRep(
        bitmapDataPlanes: nil,
        pixelsWide: sheetW,
        pixelsHigh: sheetH,
        bitsPerSample: 8,
        samplesPerPixel: 4,
        hasAlpha: true,
        isPlanar: false,
        colorSpaceName: .deviceRGB,
        bytesPerRow: 0,
        bitsPerPixel: 0
    )!

    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: sheetRep)
    if let cg = NSGraphicsContext.current?.cgContext {
        cg.setFillColor(NSColor(calibratedWhite: 0.14, alpha: 1.0).cgColor)
        cg.fill(CGRect(x: 0, y: 0, width: CGFloat(sheetW), height: CGFloat(sheetH)))

        let paragraph = NSMutableParagraphStyle()
        paragraph.alignment = .center
        let attrs: [NSAttributedString.Key: Any] = [
            .font: NSFont.monospacedSystemFont(ofSize: 12, weight: .semibold),
            .foregroundColor: NSColor(calibratedWhite: 0.88, alpha: 1.0),
            .paragraphStyle: paragraph
        ]

        for (idx, img) in pageImages.enumerated() {
            let r = idx / cols
            let c = idx % cols
            let x = pad + CGFloat(c) * (thumbW + pad)
            let yTop = CGFloat(sheetH) - pad - CGFloat(r) * (thumbH + labelH + pad)
            let imgRect = NSRect(x: x, y: yTop - thumbH, width: thumbW, height: thumbH)
            img.draw(in: imgRect, from: .zero, operation: .sourceOver, fraction: 1.0)
            cg.setStrokeColor(NSColor(calibratedWhite: 0.38, alpha: 1.0).cgColor)
            cg.setLineWidth(1.0)
            cg.stroke(imgRect)

            let label = String(format: "PAGE %02d / %02d", idx + 1, pageImages.count)
            (label as NSString).draw(in: NSRect(x: x, y: yTop - thumbH - labelH + 2, width: thumbW, height: labelH - 2), withAttributes: attrs)
        }
    }
    NSGraphicsContext.restoreGraphicsState()

    let contactFile = outDir.appendingPathComponent("qa-contact-sheet.png")
    try! sheetRep.representation(using: .png, properties: [:])!.write(to: contactFile)

    var totalAnnotations = 0
    for i in 0..<doc.pageCount {
        if let p = doc.page(at: i) {
            totalAnnotations += p.annotations.count
        }
    }
    let outlineTopCount = doc.outlineRoot?.numberOfChildren ?? 0

    let summary: [String: Any] = [
        "pageCount": doc.pageCount,
        "outlineTopLevelCount": outlineTopCount,
        "annotationCount": totalAnnotations,
        "nearBlankPages": nearBlankPages,
        "contactSheet": contactFile.path,
        "pagesDir": pagesDir.path
    ]
    let outData = try! JSONSerialization.data(withJSONObject: summary, options: [.prettyPrinted, .sortedKeys])
    print(String(data: outData, encoding: .utf8)!)
}
