// Zeichnet das App-Symbol: swift icon.swift ziel.png
import Cocoa

let size = 1024.0
let image = NSImage(size: NSSize(width: size, height: size))
image.lockFocus()
let shape = NSBezierPath(roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824), xRadius: 186, yRadius: 186)
NSGradient(starting: NSColor(red: 0.20, green: 0.55, blue: 0.93, alpha: 1),
           ending: NSColor(red: 0.07, green: 0.27, blue: 0.55, alpha: 1))!.draw(in: shape, angle: -90)
let sigma = NSAttributedString(string: "∑", attributes: [
    .font: NSFont.systemFont(ofSize: 540, weight: .semibold), .foregroundColor: NSColor.white])
let box = sigma.size()
sigma.draw(at: NSPoint(x: (size - box.width) / 2, y: (size - box.height) / 2))
image.unlockFocus()
let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
try! bitmap.representation(using: .png, properties: [:])!
    .write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
