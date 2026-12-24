import AppKit
import AVFoundation
import Combine
import ScreenCaptureKit
import SwiftUI

@MainActor
final class AppModel: ObservableObject {
    enum Phase: Equatable {
        case idle
        case countdown(Int)
        case recording
        case finishing(String)
    }

    enum SourceKind: String, CaseIterable, Identifiable {
        case display, window
        var id: String { rawValue }
    }

    // MARK: Published state

    @Published var phase: Phase = .idle
    @Published var elapsed: Double = 0
    @Published var markers: [Marker] = []
    @Published var takes: [TakeInfo] = []
    @Published var status: String = "Ready"
    @Published var errorMessage: String?
    @Published var screenPreview: CGImage?
    @Published var micLevel: Float = -160
    @Published var screenPermission = CGPreflightScreenCaptureAccess()
    /// Set when the PBA app hands over an episode: takes go to its Raw folder, clips to its Clips folder.
    @Published var episode: EpisodeHandoff?
    @Published var cueIndex = 0
    /// The take whose clips are being made right now (in the background), and the engine's latest line.
    @Published var clipsRunning: String?
    @Published var clipsNote = ""
    var folderBeforeEpisode: URL?

    @Published var displays: [SCDisplay] = []
    @Published var windows: [SCWindow] = []
    @Published var cameras: [AVCaptureDevice] = []
    @Published var microphones: [AVCaptureDevice] = []

    // MARK: Settings (remembered between launches)

    private let defaults = UserDefaults.standard
    @Published var sourceKind: SourceKind { didSet { defaults.set(sourceKind.rawValue, forKey: "sourceKind"); refreshStillPreview() } }
    @Published var displayID: CGDirectDisplayID { didSet { defaults.set(Int(displayID), forKey: "displayID"); refreshStillPreview() } }
    @Published var windowID: CGWindowID = 0 { didSet { refreshStillPreview() } }
    @Published var cameraID: String { didSet { defaults.set(cameraID, forKey: "cameraID"); reconfigureCapture() } }
    @Published var micID: String { didSet { defaults.set(micID, forKey: "micID"); reconfigureCapture() } }
    @Published var fps: Int { didSet { defaults.set(fps, forKey: "fps") } }
    @Published var quality: VideoQuality { didSet { defaults.set(quality.rawValue, forKey: "quality") } }
    @Published var recordSystemAudio: Bool { didSet { defaults.set(recordSystemAudio, forKey: "systemAudio") } }
    @Published var showCursor: Bool { didSet { defaults.set(showCursor, forKey: "showCursor") } }
    @Published var makePreview: Bool { didSet { defaults.set(makePreview, forKey: "makePreview") } }
    @Published var saveFolder: URL {
        didSet {
            // While recording for an episode the folder is that episode's Raw folder: don't remember it,
            // so Take One opens in the usual Recordings folder next time.
            if episode == nil { defaults.set(saveFolder.path, forKey: "saveFolder") }
            reloadTakes()
        }
    }

    static let none = "none"

    // MARK: Engine

    let capture = CameraMicCapture()
    private let screen = ScreenCapture()
    private var session: RecordingSession?
    private var content: SCShareableContent?
    private var recordingStartedAt: Date?
    private var takeFolder: URL?
    private var takeTitle = ""
    private var tickTimer: Timer?
    private var meterTimer: Timer?
    private var countdownTask: Task<Void, Never>?
    private var activeDisplayID: CGDirectDisplayID?

    init() {
        sourceKind = SourceKind(rawValue: defaults.string(forKey: "sourceKind") ?? "") ?? .display
        displayID = CGDirectDisplayID(defaults.integer(forKey: "displayID"))
        cameraID = defaults.string(forKey: "cameraID") ?? ""
        micID = defaults.string(forKey: "micID") ?? ""
        let savedFPS = defaults.integer(forKey: "fps")
        fps = savedFPS == 30 ? 30 : 60
        quality = VideoQuality(rawValue: defaults.string(forKey: "quality") ?? "") ?? .hevc
        recordSystemAudio = defaults.object(forKey: "systemAudio") as? Bool ?? true
        showCursor = defaults.object(forKey: "showCursor") as? Bool ?? true
        makePreview = defaults.object(forKey: "makePreview") as? Bool ?? true
        if let p = defaults.string(forKey: "saveFolder") {
            saveFolder = URL(fileURLWithPath: p, isDirectory: true)
        } else {
            saveFolder = TakeStore.defaultFolder
        }

        capture.onVideo = { @Sendable [weak self] pb, pts in self?.currentSession?.handleCamera(pb, at: pts) }
        capture.onAudio = { @Sendable [weak self] b in self?.currentSession?.handleMic(b) }
        screen.onAudio = { @Sendable [weak self] b in self?.currentSession?.handleSystemAudio(b) }
        screen.onPreview = { [weak self] img in self?.screenPreview = img }
        screen.onStop = { [weak self] err in self?.screenStreamStopped(err) }

        HotKeys.shared.register { [weak self] action in self?.handleHotKey(action) }
        reloadTakes()
        NotificationCenter.default.addObserver(forName: NSApplication.didBecomeActiveNotification, object: nil, queue: .main) { [weak self] _ in
            Task { @MainActor in self?.checkEpisodeHandoff() }
        }
        // Updates swap in only when nothing is happening: not recording or saving, not set up for an
        // episode, and no episode waiting to be picked up from the PBA app.
        Updater.shared.start { [weak self] in
            guard let self else { return false }
            return self.phase == .idle && self.episode == nil && self.clipsRunning == nil
                && !FileManager.default.fileExists(atPath: EpisodeHandoff.inbox.path)
        }
        installHelper()
    }

    /// The background helper (a LaunchAgent): files AirDropped phone videos into the episode the PBA app
    /// last sent here, then makes everything for it and sends one "Ready to approve" notification.
    /// Refreshed on every launch, so it always points at this copy of the engine.
    private func installHelper() {
        guard let engine = clipEngineFolder else { return }
        let script = engine.appendingPathComponent("install-watch.sh")
        guard FileManager.default.fileExists(atPath: script.path) else { return }
        DispatchQueue.global(qos: .utility).async {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/bin/bash")
            p.arguments = [script.path]
            let err = Pipe()
            p.standardOutput = FileHandle.nullDevice
            p.standardError = err
            var ok = (try? p.run()) != nil
            let said = err.fileHandleForReading.readDataToEndOfFile()
            if ok { p.waitUntilExit(); ok = p.terminationStatus == 0 }
            guard !ok else { return }
            let why = Self.lastLine(of: said).map { " (\($0))" } ?? ""
            Task { @MainActor in
                self.report("Take One couldn't switch on its background helper\(why), so AirDropped phone videos won't be filed by themselves. Quit and reopen Take One; if it keeps happening, tell Claude.")
            }
        }
    }

    // MARK: Episodes from the PBA app

    func checkEpisodeHandoff() {
        guard !isBusy else { return }
        let h: EpisodeHandoff
        do {
            guard let got = try EpisodeHandoff.take() else { return }
            h = got
        } catch {
            errorMessage = "The PBA app sent an episode, but Take One couldn't read it. Press Record with Take One again; if it keeps happening, tell Claude. (\(error))"
            return
        }
        try? FileManager.default.createDirectory(at: h.rawURL, withIntermediateDirectories: true)
        try? FileManager.default.createDirectory(at: h.clipsURL, withIntermediateDirectories: true)
        if episode == nil { folderBeforeEpisode = saveFolder }
        episode = h
        cueIndex = 0
        saveFolder = h.rawURL
        status = "Ready for \(h.displayName)"
        NSApp.activate(ignoringOtherApps: true)
    }

    func endEpisode() {
        guard !isBusy else { return }
        episode = nil
        cueIndex = 0
        if let f = folderBeforeEpisode { saveFolder = f }
        folderBeforeEpisode = nil
        status = "Ready"
    }

    /// Moves to the next cue. While recording, it also drops a marker named after the cue.
    func nextCue() {
        guard let ep = episode, cueIndex + 1 < ep.cues.count else { return }
        cueIndex += 1
        let cue = ep.cues[cueIndex]
        if phase == .recording, let start = recordingStartedAt {
            let t = Date().timeIntervalSince(start)
            markers.append(Marker(kind: .note, time: t, title: cue.title))
            Overlay.shared.toast("📍 \(cue.title)", on: activeDisplayID)
        }
    }

    func previousCue() {
        guard cueIndex > 0 else { return }
        cueIndex -= 1
    }

    /// Read from capture threads, so it's guarded by a lock rather than the main actor.
    private let sessionLock = NSLock()
    private nonisolated(unsafe) var _currentSession: RecordingSession?
    nonisolated var currentSession: RecordingSession? {
        sessionLock.lock(); defer { sessionLock.unlock() }
        return _currentSession
    }
    private func setCurrentSession(_ s: RecordingSession?) {
        sessionLock.lock(); _currentSession = s; sessionLock.unlock()
    }

    var isRecording: Bool { phase == .recording }
    var isBusy: Bool { phase != .idle }

    // MARK: Setup

    func onAppear() async {
        checkEpisodeHandoff()
        await requestPermissions()
        await refreshSources()
        reconfigureCapture()
        meterTimer?.invalidate()
        meterTimer = Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.micLevel = self?.capture.micLevel ?? -160 }
        }
    }

    private func requestPermissions() async {
        _ = await AVCaptureDevice.requestAccess(for: .video)
        _ = await AVCaptureDevice.requestAccess(for: .audio)
        if !CGPreflightScreenCaptureAccess() {
            _ = CGRequestScreenCaptureAccess()
        }
        screenPermission = CGPreflightScreenCaptureAccess()
    }

    func refreshSources() async {
        cameras = CameraMicCapture.cameras()
        microphones = CameraMicCapture.microphones()
        if cameraID.isEmpty { cameraID = cameras.first?.uniqueID ?? Self.none }
        if micID.isEmpty {
            micID = (AVCaptureDevice.default(for: .audio) ?? microphones.first)?.uniqueID ?? Self.none
        }
        do {
            let c = try await ScreenSources.content()
            content = c
            displays = c.displays
            windows = ScreenSources.recordableWindows(c)
            if !displays.contains(where: { $0.displayID == displayID }) {
                displayID = CGMainDisplayID()
                if !displays.contains(where: { $0.displayID == displayID }) { displayID = displays.first?.displayID ?? 0 }
            }
            if windowID == 0 || !windows.contains(where: { $0.windowID == windowID }) { windowID = windows.first?.windowID ?? 0 }
            screenPermission = true
            refreshStillPreview()
        } catch {
            screenPermission = false
            status = "Take One needs Screen Recording permission"
        }
    }

    func openScreenRecordingSettings() {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture") {
            NSWorkspace.shared.open(url)
        }
    }

    private func reconfigureCapture() {
        guard !isBusy else { return }
        let cam = (cameraID == Self.none || cameraID.isEmpty) ? nil : cameraID
        let mic = (micID == Self.none || micID.isEmpty) ? nil : micID
        capture.configure(cameraID: cam, micID: mic) { [weak self] problems in
            guard !problems.isEmpty else { return }
            Task { @MainActor in self?.report(problems.joined(separator: " ")) }
        }
    }

    private func refreshStillPreview() {
        guard !isBusy, let filter = currentFilter() else { return }
        let size = ScreenSources.pixelSize(for: filter)
        let config = SCStreamConfiguration()
        let scale = 720.0 / Double(max(size.width, 1))
        config.width = max(2, Int(Double(size.width) * scale))
        config.height = max(2, Int(Double(size.height) * scale))
        config.showsCursor = false
        SCScreenshotManager.captureImage(contentFilter: filter, configuration: config) { [weak self] image, _ in
            guard let image = image else { return }
            DispatchQueue.main.async { if self?.isBusy == false { self?.screenPreview = image } }
        }
    }

    private func currentFilter() -> SCContentFilter? {
        guard let content = content else { return nil }
        switch sourceKind {
        case .display:
            return ScreenSources.filter(display: content.displays.first { $0.displayID == displayID }, window: nil, content: content)
        case .window:
            return ScreenSources.filter(display: nil, window: windows.first { $0.windowID == windowID }, content: content)
        }
    }

    /// Shows a problem without hiding one already on screen.
    func report(_ message: String) {
        errorMessage = [errorMessage, message].compactMap { $0 }.joined(separator: "\n")
    }

    // MARK: Recording

    func toggleRecording() {
        switch phase {
        case .idle: startCountdown()
        case .countdown: cancelCountdown()
        case .recording: Task { await stopRecording() }
        case .finishing: break
        }
    }

    private func startCountdown() {
        errorMessage = nil
        countdownTask = Task { await runCountdownAndRecord() }
    }

    private func cancelCountdown() {
        countdownTask?.cancel()
    }

    private func runCountdownAndRecord() async {
        // Fresh window list (windows come and go).
        await refreshSources()
        guard let filter = currentFilter() else {
            errorMessage = screenPermission
                ? "Pick a screen or window to record first."
                : "Take One needs Screen Recording permission. Turn it on in System Settings, then quit and reopen Take One."
            return
        }
        if cameraID != Self.none, !cameraID.isEmpty, capture.cameraSize == nil {
            report("Recording without the camera: it isn't connected, or another app is using it.")
        }
        if micID != Self.none, !micID.isEmpty, !capture.hasMic {
            report("Recording without the microphone: it isn't connected, or another app is using it.")
        }
        let size = ScreenSources.pixelSize(for: filter)
        activeDisplayID = sourceKind == .display ? displayID : nil

        let folderInfo = TakeStore.newTakeFolder(in: saveFolder)
        takeFolder = folderInfo.url
        takeTitle = folderInfo.title
        markers = []
        elapsed = 0

        let plan = RecordingSession.Plan(
            folder: folderInfo.url, fps: fps, quality: quality,
            screenSize: size, cameraSize: capture.cameraSize, cameraFPS: capture.cameraFPS,
            recordMic: capture.hasMic,
            recordSystemAudio: recordSystemAudio)

        let newSession: RecordingSession
        do {
            newSession = try RecordingSession(plan: plan)
        } catch {
            errorMessage = error.localizedDescription
            return
        }
        session = newSession

        // Start the screen stream now so it's warmed up by the time the countdown ends.
        phase = .countdown(3)
        do {
            try await screen.start(filter: filter, width: size.width, height: size.height, fps: fps,
                                   systemAudio: recordSystemAudio, showCursor: showCursor)
        } catch {
            newSession.cancel()
            session = nil
            phase = .idle
            Overlay.shared.hide()
            errorMessage = "Couldn't start screen capture: \(error.localizedDescription)"
            try? FileManager.default.removeItem(at: folderInfo.url)
            return
        }

        for n in stride(from: 3, through: 1, by: -1) {
            if Task.isCancelled { break }
            phase = .countdown(n)
            Overlay.shared.countdown(n, on: activeDisplayID)
            NSSound(named: "Tink")?.play()
            try? await Task.sleep(nanoseconds: 1_000_000_000)
        }
        Overlay.shared.hide()

        if Task.isCancelled {
            newSession.cancel()
            await screen.stop()
            session = nil
            phase = .idle
            status = "Countdown cancelled"
            try? FileManager.default.removeItem(at: folderInfo.url)
            refreshStillPreview()
            return
        }

        // Route buffers first (the camera keeps its newest pre-start frame for frame 0), then start.
        setCurrentSession(newSession)
        let t0 = HostClock.now
        newSession.begin(screen: screen, at: t0)
        recordingStartedAt = Date()
        phase = .recording
        status = "Recording"
        tickTimer?.invalidate()
        tickTimer = Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self = self, let start = self.recordingStartedAt else { return }
                self.elapsed = Date().timeIntervalSince(start)
            }
        }
    }

    func stopRecording() async {
        guard phase == .recording, let s = session, let folder = takeFolder else { return }
        phase = .finishing("Saving files…")
        tickTimer?.invalidate()
        let duration = await s.finish()
        setCurrentSession(nil)
        session = nil
        await screen.stop()
        elapsed = duration

        let problems = s.problems
        var info = TakeInfo(
            folderName: folder.lastPathComponent,
            title: takeTitle,
            date: recordingStartedAt ?? Date(),
            duration: duration,
            fps: s.plan.fps,
            screenFile: "screen.mov",
            screenWidth: s.plan.screenSize.width,
            screenHeight: s.plan.screenSize.height,
            cameraFile: s.cameraWriter != nil ? "camera.mov" : nil,
            cameraWidth: s.plan.cameraSize?.width,
            cameraHeight: s.plan.cameraSize?.height,
            cameraFPS: s.cameraWriter != nil ? s.plan.cameraFPS : nil,
            micFile: s.micWriter != nil ? "mic.wav" : nil,
            systemAudioFile: s.systemWriter != nil ? "system-audio.wav" : nil,
            fcpxmlFile: "\(takeTitle).fcpxml",
            previewFile: nil,
            markers: markers)

        do {
            try TakeStore.writeSidecars(info: info, folder: folder)
        } catch {
            report("Saved the recording, but couldn't write the editor files: \(error.localizedDescription)")
        }

        if makePreview {
            phase = .finishing("Making preview.mp4…")
            var audio: [URL] = []
            if let m = info.micFile { audio.append(folder.appendingPathComponent(m)) }
            if let a = info.systemAudioFile { audio.append(folder.appendingPathComponent(a)) }
            do {
                try await PreviewExporter.export(
                    screen: folder.appendingPathComponent(info.screenFile),
                    camera: info.cameraFile.map { folder.appendingPathComponent($0) },
                    audio: audio, to: folder.appendingPathComponent("preview.mp4"), fps: info.fps)
                info.previewFile = "preview.mp4"
                try TakeStore.save(info, in: folder)
            } catch {
                report("Saved the recording, but preview.mp4 didn't finish: \(error.localizedDescription)")
            }
        }

        if !problems.isEmpty {
            report("Some tracks had trouble: " + problems.joined(separator: "; "))
        }
        status = "Saved \(takeTitle) (\(Timecode.short(duration)), \(markers.count) marker\(markers.count == 1 ? "" : "s"))"
        phase = .idle
        reloadTakes()
        refreshStillPreview()
        NSSound(named: "Glass")?.play()

        // Recording for an episode: make the clips right away and put them in the episode's Clips folder.
        if let ep = episode, let take = takes.first(where: { $0.folderName == folder.lastPathComponent }) {
            if take.cameraFile != nil {
                status = "Saved \(takeTitle). Making clips for \(ep.displayName)…"
                makeClips(take, into: ep.clipsURL)
            } else {
                // Filmed on the two phones: their videos have to reach the Mac first.
                status = "Saved \(takeTitle). AirDrop both phone videos to this Mac, then press Make clips."
            }
        }
    }

    private func screenStreamStopped(_ error: Error) {
        guard phase == .recording else { return }
        errorMessage = "Screen capture stopped: \(error.localizedDescription). Saving what was recorded."
        Task { await stopRecording() }
    }

    // MARK: Markers

    func addMarker(_ kind: Marker.Kind) {
        guard phase == .recording, let start = recordingStartedAt else { return }
        let t = Date().timeIntervalSince(start)
        markers.append(Marker(kind: kind, time: t))
        Overlay.shared.toast("\(kind.emoji) \(kind.label) · \(Timecode.short(t))", on: activeDisplayID)
    }

    private func handleHotKey(_ action: HotKeys.Action) {
        switch action {
        case .toggleRecording: toggleRecording()
        case .goodBit: addMarker(.good)
        case .cutThis: addMarker(.cut)
        case .marker: addMarker(.note)
        }
    }

    // MARK: Takes

    func reloadTakes() {
        takes = TakeStore.list(in: saveFolder)
    }

    func folder(for take: TakeInfo) -> URL {
        saveFolder.appendingPathComponent(take.folderName, isDirectory: true)
    }

    func showInFinder(_ take: TakeInfo) {
        NSWorkspace.shared.activateFileViewerSelecting([folder(for: take)])
    }

    /// Rewrites the FCPXML (in case the folder was moved) and opens it in the default editor.
    func openInEditor(_ take: TakeInfo) {
        let dir = folder(for: take)
        do {
            try TakeStore.writeSidecars(info: take, folder: dir)
            NSWorkspace.shared.open(dir.appendingPathComponent(take.fcpxmlFile))
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    // MARK: Clips

    /// The clip engine ships inside the app (Contents/Resources/clip-engine).
    var clipEngineFolder: URL? {
        guard let url = Bundle.main.resourceURL?.appendingPathComponent("clip-engine", isDirectory: true),
              FileManager.default.fileExists(atPath: url.appendingPathComponent("make-clips.sh").path) else { return nil }
        return url
    }

    func clipsFolder(for take: TakeInfo) -> URL {
        folder(for: take).appendingPathComponent("Clips", isDirectory: true)
    }

    func hasClips(_ take: TakeInfo) -> Bool {
        FileManager.default.fileExists(atPath: clipsFolder(for: take).appendingPathComponent("clips.json").path)
    }

    /// Cuts vertical clips, the cold-open hook and the edit timeline for a take.
    /// Once the clip engine is set up it runs right here, with progress in the window. The first time,
    /// setup can ask for the Mac password (Homebrew), so that one run happens in a Terminal window.
    func makeClips(_ take: TakeInfo, into episodeClips: URL? = nil) {
        guard let engine = clipEngineFolder else {
            errorMessage = "This copy of Take One was built without the clip engine. Download the latest build."
            return
        }
        guard clipsRunning == nil else { return }
        // A take in an episode's Raw folder always sends its clips to that episode's Clips folder,
        // also when Make clips is pressed again later (say, after the phone videos came in).
        var episodeClips = episodeClips
        let parent = folder(for: take).deletingLastPathComponent()
        if episodeClips == nil, parent.lastPathComponent == "Raw" {
            episodeClips = parent.deletingLastPathComponent().appendingPathComponent("Clips", isDirectory: true)
        }
        if Self.clipEngineIsSetUp(engine) {
            makeClipsHere(take, engine: engine, into: episodeClips)
        } else {
            makeClipsInTerminal(take, engine: engine, into: episodeClips)
        }
    }

    /// True once make-clips.sh has done its one-time setup: the private Python matches this build's
    /// requirements and ffmpeg is installed. (Otherwise setup may need a password: Terminal.)
    static func clipEngineIsSetUp(_ engine: URL) -> Bool {
        let fm = FileManager.default
        let env = fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Take One/clip-engine-env")
        guard fm.isExecutableFile(atPath: env.appendingPathComponent("bin/python").path),
              let want = try? Data(contentsOf: engine.appendingPathComponent("requirements.txt")),
              let have = try? Data(contentsOf: env.appendingPathComponent(".requirements")), want == have
        else { return false }
        return ["/opt/homebrew/bin", "/usr/local/bin", "/opt/homebrew/opt/ffmpeg-full/bin", "/usr/local/opt/ffmpeg-full/bin"]
            .contains { fm.isExecutableFile(atPath: $0 + "/ffmpeg") }
    }

    /// Runs make-clips.sh in the background. Its output goes to Clips/make-clips.log and its latest
    /// line shows under the take; updates wait until it's finished.
    private func makeClipsHere(_ take: TakeInfo, engine: URL, into episodeClips: URL?) {
        let made = clipsFolder(for: take)
        try? FileManager.default.createDirectory(at: made, withIntermediateDirectories: true)
        let logURL = made.appendingPathComponent("make-clips.log")
        FileManager.default.createFile(atPath: logURL.path, contents: nil)
        guard let log = try? FileHandle(forWritingTo: logURL) else {
            makeClipsInTerminal(take, engine: engine, into: episodeClips); return
        }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/bash")
        p.arguments = [engine.appendingPathComponent("make-clips.sh").path, folder(for: take).path]
        var env = ProcessInfo.processInfo.environment
        env["CLIPS_NO_OPEN"] = "1"          // Take One opens the right folder itself when it's done
        p.environment = env
        p.standardInput = FileHandle.nullDevice
        let out = Pipe()
        p.standardOutput = out
        p.standardError = out
        out.fileHandleForReading.readabilityHandler = { h in
            let data = h.availableData
            guard !data.isEmpty else { return }
            log.write(data)
            guard let line = Self.lastLine(of: data) else { return }
            Task { @MainActor [weak self] in self?.clipsNote = line }
        }
        p.terminationHandler = { p in
            out.fileHandleForReading.readabilityHandler = nil
            log.write(out.fileHandleForReading.readDataToEndOfFile())
            try? log.close()
            let status = p.terminationStatus
            Task { @MainActor [weak self] in self?.clipsFinished(take, status: status, log: logURL, into: episodeClips) }
        }
        do { try p.run() } catch {
            try? log.close()
            makeClipsInTerminal(take, engine: engine, into: episodeClips); return
        }
        clipsRunning = take.folderName
        clipsNote = "Starting…"
        errorMessage = nil
        status = "Making clips for \(take.folderName)…"
    }

    /// The last non-empty line of some engine output, without terminal colours.
    nonisolated static func lastLine(of data: Data) -> String? {
        String(decoding: data, as: UTF8.self)
            .replacingOccurrences(of: "\u{1B}\\[[0-9;]*[A-Za-z]", with: "", options: .regularExpression)
            .split(whereSeparator: \.isNewline)
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .last { !$0.isEmpty }
    }

    private func clipsFinished(_ take: TakeInfo, status code: Int32, log: URL, into episodeClips: URL?) {
        clipsRunning = nil
        clipsNote = ""
        reloadTakes()
        let made = clipsFolder(for: take)
        switch code {
        case 0:
            var show = made
            if let dest = episodeClips {
                // Copy the finished clips into the episode, where the PBA app shows them.
                let into = dest.appendingPathComponent(take.folderName, isDirectory: true)
                try? FileManager.default.createDirectory(at: into, withIntermediateDirectories: true)
                let rsync = Process()
                rsync.executableURL = URL(fileURLWithPath: "/usr/bin/rsync")
                rsync.arguments = ["-a", "--exclude", ".work", made.path + "/", into.path + "/"]
                if (try? rsync.run()) != nil {
                    rsync.waitUntilExit()
                    if rsync.terminationStatus == 0 { show = into }
                }
                if show != into {
                    report("The clips are made, but copying them into the episode's Clips folder failed, so the PBA app won't show them yet. They're in \(made.path).")
                }
            }
            NSWorkspace.shared.open(show)
            let post = show.appendingPathComponent("POST THESE.md")
            if episodeClips == nil, FileManager.default.fileExists(atPath: post.path) { NSWorkspace.shared.open(post) }
            status = "Clips ready for \(take.folderName)"
            NSSound(named: "Glass")?.play()
        case 3:
            status = "Waiting for the phone videos: AirDrop both to this Mac, then press Make clips."
        default:
            let last = (try? Data(contentsOf: log)).flatMap(Self.lastLine(of:)) ?? ""
            errorMessage = "Making clips didn't finish: \(last)\nThe whole log is in \(log.path). Tell Claude in the project."
            status = "Clips didn't finish"
        }
    }

    /// First run: setup may install Homebrew and ask for the Mac password, so it runs in Terminal.
    private func makeClipsInTerminal(_ take: TakeInfo, engine: URL, into episodeClips: URL?) {
        func q(_ s: String) -> String { "'" + s.replacingOccurrences(of: "'", with: "'\\''") + "'" }
        var script = """
        #!/bin/bash
        clear
        exec /bin/bash \(q(engine.appendingPathComponent("make-clips.sh").path)) \(q(folder(for: take).path))

        """
        if let dest = episodeClips {
            // Copy the finished clips into the episode, where the PBA app shows them.
            let made = clipsFolder(for: take).path, into = dest.appendingPathComponent(take.folderName, isDirectory: true).path
            script = """
            #!/bin/bash
            clear
            CLIPS_NO_OPEN=1 /bin/bash \(q(engine.appendingPathComponent("make-clips.sh").path)) \(q(folder(for: take).path)) && \\
              [ -d \(q(made)) ] && mkdir -p \(q(into)) && /usr/bin/rsync -a --exclude .work \(q(made))/ \(q(into))/ && \\
              open \(q(into)) && \\
              printf "\\n\\033[1;32m✓ The clips are in the episode's Clips folder. The PBA app shows them on the episode page.\\033[0m\\n"

            """
        }
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("Make clips \(UUID().uuidString.prefix(6)).command")
        do {
            try script.write(to: url, atomically: true, encoding: .utf8)
            try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: url.path)
            NSWorkspace.shared.open(url)
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func openClips(_ take: TakeInfo) {
        NSWorkspace.shared.open(clipsFolder(for: take))
    }

    func playPreview(_ take: TakeInfo) {
        let dir = folder(for: take)
        let file = take.previewFile ?? take.screenFile
        NSWorkspace.shared.open(dir.appendingPathComponent(file))
    }

    func chooseSaveFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.prompt = "Save takes here"
        panel.directoryURL = saveFolder
        if panel.runModal() == .OK, let url = panel.url { saveFolder = url }
    }
}
