import AppKit
import CoreImage
import CoreMedia
import ScreenCaptureKit

/// Wraps an SCStream. Keeps the latest full frame for the constant-frame-rate writer,
/// forwards system audio, and produces a small preview image a few times a second.
final class ScreenCapture: NSObject, SCStreamOutput, SCStreamDelegate {
    private var stream: SCStream?
    private let videoQueue = DispatchQueue(label: "takeone.screen.video", qos: .userInteractive)
    private let audioQueue = DispatchQueue(label: "takeone.screen.audio", qos: .userInteractive)
    private let lock = NSLock()
    private var latest: CVPixelBuffer?
    private var lastPreview: CFTimeInterval = 0
    private let ciContext = CIContext(options: [.cacheIntermediates: false])

    /// System audio sample buffers (already host-clock timed).
    var onAudio: ((CMSampleBuffer) -> Void)?
    /// Small preview frames, delivered on the main thread.
    var onPreview: ((CGImage) -> Void)?
    var onStop: ((Error) -> Void)?

    func start(filter: SCContentFilter, width: Int, height: Int, fps: Int, systemAudio: Bool, showCursor: Bool) async throws {
        let config = SCStreamConfiguration()
        config.width = width
        config.height = height
        config.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(fps))
        config.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
        config.colorSpaceName = CGColorSpace.sRGB
        config.colorMatrix = CGDisplayStream.yCbCrMatrix_ITU_R_709_2
        config.queueDepth = 8
        config.showsCursor = showCursor
        config.scalesToFit = true
        if systemAudio {
            config.capturesAudio = true
            config.sampleRate = 48_000
            config.channelCount = 2
            config.excludesCurrentProcessAudio = true
        }

        let s = SCStream(filter: filter, configuration: config, delegate: self)
        try s.addStreamOutput(self, type: .screen, sampleHandlerQueue: videoQueue)
        if systemAudio {
            try s.addStreamOutput(self, type: .audio, sampleHandlerQueue: audioQueue)
        }
        try await s.startCapture()
        stream = s
    }

    func stop() async {
        if let s = stream {
            try? await s.stopCapture()
        }
        stream = nil
        lock.withLock { latest = nil }
    }

    /// The most recent complete frame (or nil before the first one arrives).
    func latestFrame() -> CVPixelBuffer? {
        lock.lock(); defer { lock.unlock() }
        return latest
    }

    // MARK: SCStreamOutput

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard sampleBuffer.isValid else { return }
        switch type {
        case .screen:
            guard let attachments = CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]],
                  let rawStatus = attachments.first?[.status] as? Int,
                  let status = SCFrameStatus(rawValue: rawStatus),
                  status == .complete,
                  let pb = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
            lock.lock(); latest = pb; lock.unlock()
            makePreviewIfDue(pb)
        case .audio:
            onAudio?(sampleBuffer)
        default:
            break
        }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        DispatchQueue.main.async { self.onStop?(error) }
    }

    private func makePreviewIfDue(_ pb: CVPixelBuffer) {
        guard onPreview != nil else { return }
        let now = CACurrentMediaTime()
        guard now - lastPreview > 0.25 else { return }
        lastPreview = now
        let image = CIImage(cvPixelBuffer: pb)
        let scale = 720.0 / max(image.extent.width, 1)
        let small = image.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        guard let cg = ciContext.createCGImage(small, from: small.extent) else { return }
        DispatchQueue.main.async { self.onPreview?(cg) }
    }
}

/// Helpers for listing what can be recorded.
enum ScreenSources {
    static func content() async throws -> SCShareableContent {
        // All windows (not just on-screen ones) so Take One itself is always found and excluded,
        // even when its main window is closed and you start from the menu bar.
        try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: false)
    }

    static func recordableWindows(_ content: SCShareableContent) -> [SCWindow] {
        let me = Bundle.main.bundleIdentifier
        return content.windows.filter { w in
            w.windowLayer == 0
                && w.isOnScreen
                && w.frame.width > 120 && w.frame.height > 80
                && w.owningApplication?.bundleIdentifier != me
                && !(w.owningApplication?.applicationName ?? "").isEmpty
        }
        .sorted { ($0.owningApplication?.applicationName ?? "") < ($1.owningApplication?.applicationName ?? "") }
    }

    static func windowLabel(_ w: SCWindow) -> String {
        let app = w.owningApplication?.applicationName ?? "Window"
        if let t = w.title, !t.isEmpty { return "\(app): \(t)" }
        return app
    }

    static func displayLabel(_ d: SCDisplay, index: Int) -> String {
        let name = NSScreen.screens.first(where: { $0.displayID == d.displayID })?.localizedName ?? "Display \(index + 1)"
        return "\(name) (\(d.width)×\(d.height))"
    }

    /// Builds a filter that records the display (minus Take One's own windows) or one window.
    static func filter(display: SCDisplay?, window: SCWindow?, content: SCShareableContent) -> SCContentFilter? {
        if let window = window {
            return SCContentFilter(desktopIndependentWindow: window)
        }
        guard let display = display else { return nil }
        let me = Bundle.main.bundleIdentifier
        let mine = content.applications.filter { $0.bundleIdentifier == me }
        return SCContentFilter(display: display, excludingApplications: mine, exceptingWindows: [])
    }

    /// Output pixel size for a filter (native Retina resolution), rounded to even numbers.
    static func pixelSize(for filter: SCContentFilter) -> (width: Int, height: Int) {
        let scale = CGFloat(filter.pointPixelScale)
        var w = Int((filter.contentRect.width * scale).rounded())
        var h = Int((filter.contentRect.height * scale).rounded())
        // HEVC tops out at 8192 wide; keep the aspect ratio if we have to scale down.
        if w > 8192 { h = h * 8192 / w; w = 8192 }
        if h > 4320 { w = w * 4320 / h; h = 4320 }
        return (max(2, w & ~1), max(2, h & ~1))
    }
}

extension NSScreen {
    var displayID: CGDirectDisplayID {
        (deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value ?? 0
    }
}
