// snapshot.swift <html file> <out.png> [width] [height] [js to run before the snapshot]
import AppKit
import WebKit

let args = CommandLine.arguments
let url = URL(fileURLWithPath: args[1])
let out = URL(fileURLWithPath: args[2])
let width = args.count > 3 ? Double(args[3])! : 1280
let height = args.count > 4 ? Double(args[4])! : 1600
let script = args.count > 5 ? args[5] : ""

class Delegate: NSObject, WKNavigationDelegate {
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        webView.evaluateJavaScript(script.isEmpty ? "0" : script) { _, error in
            if let error { print("script error: \(error)") }
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
                let config = WKSnapshotConfiguration()
                webView.takeSnapshot(with: config) { image, error in
                    guard let image, let tiff = image.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
                          let png = rep.representation(using: .png, properties: [:]) else {
                        print("snapshot failed: \(String(describing: error))"); exit(1)
                    }
                    try! png.write(to: out)
                    exit(0)
                }
            }
        }
    }
}

let app = NSApplication.shared
let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: width, height: height), styleMask: [.borderless], backing: .buffered, defer: false)
let webView = WKWebView(frame: window.contentView!.bounds)
let delegate = Delegate()
webView.navigationDelegate = delegate
window.contentView!.addSubview(webView)
webView.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
DispatchQueue.main.asyncAfter(deadline: .now() + 60) { print("timeout"); exit(2) }
app.run()
