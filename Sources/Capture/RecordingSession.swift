import AVFoundation
import CoreMedia
import ScreenCaptureKit

/// One take in progress: owns the writers and routes buffers into them.
///
/// Sync model: every file starts at the same host-clock instant `startTime` (the moment the
/// countdown ends) and ends at the same `endTime`. The screen is written at a constant
/// frame rate from a timer that samples the latest captured frame; the camera keeps its
/// own timestamps; audio is padded/trimmed to stay locked to the clock.
final class RecordingSession {
    struct Plan {
        var folder: URL
        var fps: Int
        var quality: VideoQuality
        var screenSize: (width: Int, height: Int)
        var cameraSize: (width: Int, height: Int)?
        var cameraFPS: Int
        var recordMic: Bool
        var recordSystemAudio: Bool
    }

    let plan: Plan
    let screenWriter: VideoFileWriter
    let cameraWriter: VideoFileWriter?
    let micWriter: AudioFileWriter?
    let systemWriter: AudioFileWriter?

    private(set) var startTime: CMTime?
    private(set) var endTime: CMTime?
    private var timer: DispatchSourceTimer?
    private var lastScreenIndex = -1
    private var lastScreenFrame: CVPixelBuffer?
    private weak var screen: ScreenCapture?

    // Camera: keep the newest frame from before the start so frame 0 isn't black.
    private var heldCameraFrame: CVPixelBuffer?
    private var cameraStarted = false

    init(plan: Plan) throws {
        self.plan = plan
        let fm = FileManager.default
        try fm.createDirectory(at: plan.folder, withIntermediateDirectories: true)
        screenWriter = try VideoFileWriter(
            url: plan.folder.appendingPathComponent("screen.mov"),
            width: plan.screenSize.width, height: plan.screenSize.height,
            fps: plan.fps, quality: plan.quality, label: "screen")
        if let cam = plan.cameraSize {
            cameraWriter = try VideoFileWriter(
                url: plan.folder.appendingPathComponent("camera.mov"),
                width: cam.width, height: cam.height,
                fps: plan.cameraFPS, quality: plan.quality == .prores ? .prores : .hevc, label: "camera")
        } else {
            cameraWriter = nil
        }
        micWriter = plan.recordMic
            ? try AudioFileWriter(url: plan.folder.appendingPathComponent("mic.wav"), channels: 1, label: "mic") : nil
        systemWriter = plan.recordSystemAudio
            ? try AudioFileWriter(url: plan.folder.appendingPathComponent("system-audio.wav"), channels: 2, label: "system") : nil
    }

    /// Starts all files at the same instant and begins the constant-frame-rate screen timer.
    func begin(screen: ScreenCapture, at t0: CMTime) {
        self.screen = screen
        startTime = t0
        screenWriter.queue.sync { screenWriter.begin(at: t0) }
        if let cw = cameraWriter { cw.queue.sync { cw.begin(at: t0) } }
        micWriter?.begin(at: t0)
        systemWriter?.begin(at: t0)

        let frameNanos = 1_000_000_000 / plan.fps
        let timer = DispatchSource.makeTimerSource(flags: .strict, queue: screenWriter.queue)
        timer.schedule(deadline: .now(), repeating: .nanoseconds(frameNanos), leeway: .microseconds(500))
        timer.setEventHandler { [weak self] in self?.tickScreen() }
        self.timer = timer
        timer.resume()
    }

    /// Runs on the screen writer's queue every frame period.
    private func tickScreen() {
        guard let t0 = startTime, endTime == nil else { return }
        let elapsed = CMTimeGetSeconds(CMTimeSubtract(HostClock.now, t0))
        guard elapsed >= 0 else { return }
        let index = Int(elapsed * Double(plan.fps))
        guard index > lastScreenIndex else { return }
        let frame = screen?.latestFrame() ?? lastScreenFrame
        guard let pb = frame else { return }
        // Fill any missed ticks (keeps the file truly constant frame rate).
        let first = max(lastScreenIndex + 1, index - 4)
        for i in first...index {
            screenWriter.append(pb, at: CMTimeAdd(t0, CMTime(value: CMTimeValue(i), timescale: CMTimeScale(plan.fps))))
        }
        lastScreenIndex = index
        lastScreenFrame = pb
    }

    /// Camera frames arrive here (host-clock timestamps).
    func handleCamera(_ pb: CVPixelBuffer, at pts: CMTime) {
        guard let cw = cameraWriter else { return }
        cw.queue.async {
            guard let t0 = self.startTime else {
                self.heldCameraFrame = pb
                return
            }
            if let end = self.endTime, pts > end { return }
            if pts < t0 { self.heldCameraFrame = pb; return }
            if !self.cameraStarted {
                self.cameraStarted = true
                if let held = self.heldCameraFrame, pts > t0 { cw.append(held, at: t0) }
                self.heldCameraFrame = nil
            }
            cw.append(pb, at: pts)
        }
    }

    func handleMic(_ buffer: CMSampleBuffer) {
        guard startTime != nil else { return }
        micWriter?.append(buffer)
    }

    func handleSystemAudio(_ buffer: CMSampleBuffer) {
        guard startTime != nil else { return }
        systemWriter?.append(buffer)
    }

    /// Ends every file at the same instant. Returns the take length in seconds.
    func finish() async -> Double {
        let end = HostClock.now
        let t0 = startTime ?? end
        // Write the final screen frames up to the end, then stop the timer.
        screenWriter.queue.sync {
            self.tickScreen()
            self.endTime = end
            self.timer?.cancel()
            self.timer = nil
        }
        if let cw = cameraWriter { cw.queue.sync { self.endTime = end } }
        await screenWriter.finish(at: end)
        if let w = cameraWriter { await w.finish(at: end) }
        if let w = micWriter { await w.finish(at: end) }
        if let w = systemWriter { await w.finish(at: end) }
        lastScreenFrame = nil
        heldCameraFrame = nil
        return max(0, CMTimeGetSeconds(CMTimeSubtract(end, t0)))
    }

    func cancel() {
        screenWriter.queue.sync {
            self.endTime = HostClock.now
            self.timer?.cancel()
            self.timer = nil
        }
        screenWriter.cancel()
        cameraWriter?.cancel()
        micWriter?.cancel()
        systemWriter?.cancel()
    }

    /// Any writer errors, for the status line.
    var problems: [String] {
        var out: [String] = []
        func check(_ name: String, _ status: AVAssetWriter.Status, _ error: Error?) {
            if status == .failed { out.append("\(name): \(error?.localizedDescription ?? "failed")") }
        }
        check("Screen", screenWriter.status, screenWriter.error)
        if let w = cameraWriter { check("Camera", w.status, w.error) }
        if let w = micWriter { check("Mic", w.status, w.error) }
        if let w = systemWriter { check("System audio", w.status, w.error) }
        if screenWriter.framesDropped > 0 {
            out.append("Screen: \(screenWriter.framesDropped) frames skipped (the Mac was busy; try 30 fps or HEVC)")
        }
        for (name, w) in [("Mic", micWriter), ("System audio", systemWriter)] {
            if let w, w.framesLost > 0 {
                out.append("\(name): \(w.framesLost * 1000 / 48_000) ms of sound lost while the Mac was busy (sync kept)")
            }
        }
        return out
    }
}
