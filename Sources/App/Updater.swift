import AppKit
import Foundation

/// Keeps Take One up to date by itself, so it never has to be downloaded or installed again.
///
/// Every merge to main builds a new "latest" release with a small version.json beside TakeOne.zip.
/// Take One checks it when it opens, when it comes to the front (at most every 30 minutes) and every
/// 2 hours. A newer build is downloaded and signed with this Mac's own key in the background
/// (scripts/update.sh, bundled in the app), then swapped in at a quiet moment: never while recording,
/// counting down, saving, or set up for an episode, and only when Take One isn't the app in front
/// (or when it quits). It reopens by itself, behind your other windows, with every setting and
/// permission kept.
@MainActor
final class Updater: ObservableObject {
    static let shared = Updater()

    @Published private(set) var note: String = ""

    private let versionURL = URL(string: "https://github.com/jherrdog/take-one/releases/download/latest/version.json")!
    private var isQuiet: () -> Bool = { false }
    private var stagedBuild: Int?
    private var staging = false
    private var lastCheck = Date.distantPast
    private var timer: Timer?

    var currentBuild: Int { Int(Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "") ?? 0 }
    private var script: String? { Bundle.main.path(forResource: "update", ofType: "sh") }
    private var appPath: String { Bundle.main.bundlePath }

    /// Updating only makes sense for the real app in a folder we can write to (not a build run from
    /// Terminal, not a copy macOS moved somewhere temporary because it was opened from Downloads).
    private var canUpdate: Bool {
        appPath.hasSuffix(".app") && !appPath.contains("/AppTranslocation/") && script != nil
            && FileManager.default.isWritableFile(atPath: (appPath as NSString).deletingLastPathComponent)
    }

    func start(isQuiet: @escaping () -> Bool) {
        self.isQuiet = isQuiet
        note = "Build \(currentBuild)"
        guard canUpdate, currentBuild > 0 else { return }
        let nc = NotificationCenter.default
        nc.addObserver(forName: NSApplication.didBecomeActiveNotification, object: nil, queue: .main) { _ in
            Task { @MainActor in Updater.shared.check(minGap: 30 * 60) }
        }
        nc.addObserver(forName: NSApplication.didResignActiveNotification, object: nil, queue: .main) { _ in
            Task { @MainActor in Updater.shared.installIfQuiet() }
        }
        nc.addObserver(forName: NSApplication.willTerminateNotification, object: nil, queue: .main) { _ in
            MainActor.assumeIsolated { Updater.shared.installOnQuit() }
        }
        timer = Timer.scheduledTimer(withTimeInterval: 2 * 60 * 60, repeats: true) { _ in
            Task { @MainActor in Updater.shared.check(minGap: 0) }
        }
        // While an update is waiting, look for a quiet moment every few minutes.
        Timer.scheduledTimer(withTimeInterval: 5 * 60, repeats: true) { _ in
            Task { @MainActor in Updater.shared.installIfQuiet() }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 8) { Updater.shared.check(minGap: 0) }
    }

    func checkNow() { check(minGap: 0, saySo: true) }

    private func check(minGap: TimeInterval, saySo: Bool = false) {
        guard canUpdate, !staging, Date().timeIntervalSince(lastCheck) >= minGap else { return }
        lastCheck = Date()
        Task {
            guard let latest = await Self.latestBuild(from: versionURL) else {
                if saySo { note = "Build \(currentBuild) · couldn't check for updates (offline?)" }
                return
            }
            if latest <= currentBuild {
                note = "Build \(currentBuild) · up to date"
                return
            }
            if let s = stagedBuild, s >= latest { installIfQuiet(); return }
            await stage(latest)
        }
    }

    private static func latestBuild(from url: URL) async -> Int? {
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 20)
        req.setValue("TakeOne-updater", forHTTPHeaderField: "User-Agent")
        guard let (data, resp) = try? await URLSession.shared.data(for: req),
              (resp as? HTTPURLResponse)?.statusCode == 200,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
        if let n = obj["build"] as? Int { return n }
        if let s = obj["build"] as? String { return Int(s) }
        return nil
    }

    private func stage(_ build: Int) async {
        guard let script else { return }
        staging = true
        note = "Build \(currentBuild) · getting build \(build)…"
        let result = await Self.run("/bin/bash", [script, "stage"])
        staging = false
        if result.status == 0, let got = Int(result.out.trimmingCharacters(in: .whitespacesAndNewlines)), got > currentBuild {
            stagedBuild = got
            note = "Build \(currentBuild) · build \(got) installs itself when you're not recording"
            installIfQuiet()
        } else {
            note = "Build \(currentBuild) · update didn't download; will try again later"
            NSLog("Take One update failed: \(result.err)")
        }
    }

    /// Swap in a waiting update now, if this is a quiet moment: nothing in progress and you're in another app.
    func installIfQuiet() {
        guard stagedBuild != nil, isQuiet(), !NSApp.isActive else { return }
        // Quit only once the swap helper is really running: if it couldn't start, Take One stays open
        // (and tries again at quit) instead of closing and never coming back.
        if swap(reopen: "--open-bg") { NSApp.terminate(nil) }
    }

    private func installOnQuit() {
        guard stagedBuild != nil else { return }
        swap(reopen: nil)
    }

    private var swapped = false
    /// Starts the swap helper. Returns true when it is running (or already was).
    @discardableResult
    private func swap(reopen: String?) -> Bool {
        if swapped { return true }
        guard let script else { return false }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/bash")
        var args = [script, "swap", "--app", appPath, "--wait", String(ProcessInfo.processInfo.processIdentifier)]
        if let reopen { args.append(reopen) }
        // The script outlives Take One: it waits for it to quit, swaps the new build in and reopens it.
        let copy = NSTemporaryDirectory() + "take-one-update-\(UUID().uuidString).sh"
        if (try? FileManager.default.copyItem(atPath: script, toPath: copy)) != nil { args[0] = copy }
        p.arguments = args
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        do { try p.run() } catch {
            NSLog("Take One update: couldn't start the swap helper: \(error)")
            return false
        }
        swapped = true
        return true
    }

    private static func run(_ exe: String, _ args: [String]) async -> (status: Int32, out: String, err: String) {
        await withCheckedContinuation { cont in
            DispatchQueue.global().async {
                let p = Process()
                p.executableURL = URL(fileURLWithPath: exe)
                p.arguments = args
                let o = Pipe(), e = Pipe()
                p.standardOutput = o
                p.standardError = e
                do { try p.run() } catch { cont.resume(returning: (-1, "", error.localizedDescription)); return }
                let od = o.fileHandleForReading.readDataToEndOfFile()
                let ed = e.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
                cont.resume(returning: (p.terminationStatus, String(decoding: od, as: UTF8.self), String(decoding: ed, as: UTF8.self)))
            }
        }
    }
}
