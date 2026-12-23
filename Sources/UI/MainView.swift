import AVFoundation
import ScreenCaptureKit
import SwiftUI

struct MainView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider()
            HStack(alignment: .top, spacing: 0) {
                VStack(spacing: 0) {
                    ScrollView {
                        SourcesPanel().padding(16)
                    }
                    UpdateNote()
                }
                .frame(width: 330)
                Divider()
                VStack(spacing: 14) {
                    if model.episode != nil { EpisodeBanner() }
                    CombinedPreview()
                    RecordControls()
                    if model.isRecording || !model.markers.isEmpty { MarkerStrip() }
                    TakesList()
                }
                .padding(16)
            }
        }
        .frame(minWidth: 980, minHeight: 680)
        .task { await model.onAppear() }
    }

    private var header: some View {
        HStack(spacing: 10) {
            HStack(spacing: 0) {
                Text("TAKE ").foregroundStyle(.primary)
                Text("ONE").foregroundStyle(.red)
            }
            .font(.system(size: 22, weight: .black))
            Text("for Pastor Builds Apps")
                .font(.callout).foregroundStyle(.secondary)
            Spacer()
            StatusPill()
        }
        .padding(.horizontal, 16).padding(.vertical, 10)
    }
}

/// "Build 42 · up to date": Take One keeps itself current (see Updater).
struct UpdateNote: View {
    @ObservedObject private var updater = Updater.shared
    var body: some View {
        Text(updater.note)
            .font(.caption2).foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 16).padding(.vertical, 8)
            .help("Take One updates itself. New builds install when you're not recording, and keep your settings and permissions.")
    }
}

struct StatusPill: View {
    @EnvironmentObject var model: AppModel
    var body: some View {
        HStack(spacing: 6) {
            switch model.phase {
            case .idle:
                Circle().fill(.green).frame(width: 8, height: 8)
                Text(model.status).lineLimit(1)
            case .countdown(let n):
                Circle().fill(.orange).frame(width: 8, height: 8)
                Text("Starting in \(n)…")
            case .recording:
                Circle().fill(.red).frame(width: 8, height: 8)
                Text("REC \(Timecode.short(model.elapsed))").monospacedDigit().bold()
            case .finishing(let msg):
                ProgressView().controlSize(.small)
                Text(msg)
            }
        }
        .font(.callout)
        .padding(.horizontal, 10).padding(.vertical, 5)
        .background(Capsule().fill(Color.secondary.opacity(0.12)))
    }
}

// MARK: Sources

struct SourcesPanel: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            if !model.screenPermission {
                VStack(alignment: .leading, spacing: 8) {
                    Label("Screen Recording permission needed", systemImage: "exclamationmark.triangle.fill")
                        .foregroundStyle(.orange).bold()
                    Text("Turn on Take One in System Settings › Privacy & Security › Screen & System Audio Recording, then quit and reopen Take One.")
                        .font(.callout).foregroundStyle(.secondary)
                    Button("Open System Settings") { model.openScreenRecordingSettings() }
                }
                .padding(12)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.orange.opacity(0.1)))
            }

            section("Screen") {
                Picker("", selection: $model.sourceKind) {
                    Text("Whole display").tag(AppModel.SourceKind.display)
                    Text("One window").tag(AppModel.SourceKind.window)
                }
                .pickerStyle(.segmented).labelsHidden()

                if model.sourceKind == .display {
                    Picker("Display", selection: $model.displayID) {
                        ForEach(Array(model.displays.enumerated()), id: \.element.displayID) { i, d in
                            Text(ScreenSources.displayLabel(d, index: i)).tag(d.displayID)
                        }
                    }
                } else {
                    Picker("Window", selection: $model.windowID) {
                        ForEach(model.windows, id: \.windowID) { w in
                            Text(ScreenSources.windowLabel(w)).lineLimit(1).tag(w.windowID)
                        }
                    }
                }
                HStack {
                    Toggle("Show cursor", isOn: $model.showCursor)
                    Spacer()
                    Button { Task { await model.refreshSources() } } label: { Image(systemName: "arrow.clockwise") }
                        .help("Refresh displays, windows, cameras and mics")
                }
                Picker("Frame rate", selection: $model.fps) {
                    Text("60 fps (smooth)").tag(60)
                    Text("30 fps").tag(30)
                }
            }

            section("Camera") {
                Picker("Camera", selection: $model.cameraID) {
                    Text("No camera").tag(AppModel.none)
                    ForEach(model.cameras, id: \.uniqueID) { c in Text(c.localizedName).tag(c.uniqueID) }
                }
                .labelsHidden()
            }

            section("Audio") {
                Picker("Microphone", selection: $model.micID) {
                    Text("No microphone").tag(AppModel.none)
                    ForEach(model.microphones, id: \.uniqueID) { m in Text(m.localizedName).tag(m.uniqueID) }
                }
                LevelMeter(db: model.micLevel)
                Toggle("Record Mac sound (system audio)", isOn: $model.recordSystemAudio)
            }

            section("Files") {
                Picker("Quality", selection: $model.quality) {
                    ForEach(VideoQuality.allCases) { q in Text(q.label).tag(q) }
                }
                Toggle("Also make a combined preview.mp4", isOn: $model.makePreview)
                HStack {
                    Text(model.saveFolder.path)
                        .font(.caption).foregroundStyle(.secondary)
                        .lineLimit(2).truncationMode(.middle)
                    Spacer()
                    Button("Change…") { model.chooseSaveFolder() }
                }
            }

            section("Hotkeys (work in any app)") {
                VStack(alignment: .leading, spacing: 4) {
                    hotkey(.toggleRecording, "Start / stop")
                    hotkey(.goodBit, "✅ Good bit")
                    hotkey(.cutThis, "✂️ Cut this")
                    hotkey(.marker, "📍 Marker")
                }
            }
        }
        .disabled(model.isBusy)
    }

    private func hotkey(_ a: HotKeys.Action, _ label: String) -> some View {
        HStack {
            Text(a.display).font(.system(.callout, design: .monospaced)).frame(width: 70, alignment: .leading)
            Text(label).font(.callout)
        }
    }

    private func section<C: View>(_ title: String, @ViewBuilder content: () -> C) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title.uppercased()).font(.caption.weight(.heavy)).foregroundStyle(.secondary)
            content()
        }
    }
}

struct LevelMeter: View {
    var db: Float
    var body: some View {
        GeometryReader { geo in
            let level = CGFloat(max(0, min(1, (db + 60) / 60)))
            ZStack(alignment: .leading) {
                RoundedRectangle(cornerRadius: 3).fill(Color.secondary.opacity(0.15))
                RoundedRectangle(cornerRadius: 3)
                    .fill(level > 0.9 ? Color.red : (level > 0.7 ? Color.yellow : Color.green))
                    .frame(width: geo.size.width * level)
            }
        }
        .frame(height: 6)
        .animation(.linear(duration: 0.1), value: db)
    }
}

// MARK: Preview

struct CombinedPreview: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        ZStack(alignment: .bottomTrailing) {
            RoundedRectangle(cornerRadius: 12).fill(Color.black)
            if let img = model.screenPreview {
                Image(decorative: img, scale: 1)
                    .resizable().aspectRatio(contentMode: .fit)
                    .clipShape(RoundedRectangle(cornerRadius: 12))
            } else {
                Text("Screen preview").foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            if model.cameraID != AppModel.none {
                CameraPreview(session: model.capture.session)
                    .frame(width: 200, height: 112)
                    .clipShape(RoundedRectangle(cornerRadius: 10))
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.white.opacity(0.6), lineWidth: 2))
                    .padding(12)
            }
            if case .countdown(let n) = model.phase {
                Text("\(n)")
                    .font(.system(size: 96, weight: .black, design: .rounded))
                    .foregroundStyle(.white)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(Color.black.opacity(0.4))
            }
        }
        .frame(maxWidth: .infinity)
        .frame(height: 300)
    }
}

struct CameraPreview: NSViewRepresentable {
    let session: AVCaptureSession

    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        view.wantsLayer = true
        let layer = AVCaptureVideoPreviewLayer(session: session)
        layer.videoGravity = .resizeAspectFill
        if let c = layer.connection, c.isVideoMirroringSupported {
            c.automaticallyAdjustsVideoMirroring = false
            c.isVideoMirrored = true
        }
        view.layer = layer
        return view
    }

    func updateNSView(_ nsView: NSView, context: Context) {}
}

// MARK: Controls

struct RecordControls: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            buttons
            if let err = model.errorMessage {
                Text(err).font(.caption).foregroundStyle(.red).lineLimit(6).textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var buttons: some View {
        HStack(spacing: 10) {
            Button {
                model.toggleRecording()
            } label: {
                HStack(spacing: 8) {
                    Image(systemName: model.isRecording ? "stop.fill" : "record.circle")
                    Text(buttonTitle).bold()
                }
                .frame(minWidth: 220)
                .padding(.vertical, 6)
            }
            .buttonStyle(.borderedProminent)
            .tint(model.isRecording ? .gray : .red)
            .controlSize(.large)
            .disabled({ if case .finishing = model.phase { return true }; return false }())

            if model.isRecording {
                Button("✅ Good bit") { model.addMarker(.good) }
                Button("✂️ Cut this") { model.addMarker(.cut) }
                Button("📍 Marker") { model.addMarker(.note) }
            }
            Spacer()
        }
    }

    private var buttonTitle: String {
        switch model.phase {
        case .idle: return "Record  (⌃⌥⌘R)"
        case .countdown: return "Cancel countdown"
        case .recording: return "Stop  \(Timecode.short(model.elapsed))"
        case .finishing: return "Saving…"
        }
    }
}

struct MarkerStrip: View {
    @EnvironmentObject var model: AppModel
    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                if model.markers.isEmpty {
                    Text("Drop markers with ⌃⌥⌘G (good bit), ⌃⌥⌘X (cut this), ⌃⌥⌘M (marker)")
                        .font(.caption).foregroundStyle(.secondary)
                }
                ForEach(model.markers) { m in
                    Text("\(m.kind.emoji) \(Timecode.short(m.time))")
                        .font(.caption.monospacedDigit())
                        .padding(.horizontal, 8).padding(.vertical, 4)
                        .background(Capsule().fill(Color.secondary.opacity(0.15)))
                }
            }
        }
    }
}

struct TakesList: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text("RECENT TAKES").font(.caption.weight(.heavy)).foregroundStyle(.secondary)
                Spacer()
                Button("Open takes folder") { NSWorkspace.shared.open(model.saveFolder) }
                    .buttonStyle(.link).font(.caption)
            }
            if model.takes.isEmpty {
                Text("Your takes will show up here. Each one is a folder with separate screen, camera and audio files plus a timeline file for Final Cut Pro or DaVinci Resolve.")
                    .font(.callout).foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.vertical, 8)
                Spacer()
            } else {
                List(model.takes) { take in
                    TakeRow(take: take)
                }
                .listStyle(.inset)
            }
        }
    }
}

struct TakeRow: View {
    @EnvironmentObject var model: AppModel
    let take: TakeInfo

    var body: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 2) {
                Text(take.folderName).bold().lineLimit(1)
                Text(details).font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            if model.hasClips(take) {
                Button("Clips") { model.openClips(take) }
                    .help("Open the finished vertical clips, the cold-open hook and the captions to paste")
            }
            if model.clipsRunning == take.folderName {
                ProgressView().controlSize(.small)
                Text(model.clipsNote).font(.caption).foregroundStyle(.secondary).lineLimit(1).frame(maxWidth: 220)
                    .help(model.clipsNote)
            }
            Button(model.hasClips(take) ? "Redo clips" : "Make clips") { model.makeClips(take) }
                .disabled(model.clipsRunning != nil)
                .help("Cuts 3 to 5 vertical clips for Shorts, Reels and TikTok, plus a cold-open hook and an edit timeline, into a Clips folder in this take")
            Button("Open in editor") { model.openInEditor(take) }
                .help("Opens the timeline (FCPXML) in Final Cut Pro. For DaVinci Resolve: File › Import › Timeline and pick the .fcpxml in the take folder.")
            Button { model.playPreview(take) } label: { Image(systemName: "play.fill") }
                .help("Play the combined preview")
            Button { model.showInFinder(take) } label: { Image(systemName: "folder") }
                .help("Show in Finder")
        }
        .padding(.vertical, 3)
    }

    private var details: String {
        var parts = [Timecode.short(take.duration), "\(take.screenWidth)×\(take.screenHeight) @ \(take.fps)"]
        if take.cameraFile != nil { parts.append("camera") }
        if take.micFile != nil { parts.append("mic") }
        if take.systemAudioFile != nil { parts.append("Mac sound") }
        let good = take.markers.filter { $0.kind == .good }.count
        let cut = take.markers.filter { $0.kind == .cut }.count
        let other = take.markers.count - good - cut
        if good > 0 { parts.append("✅\(good)") }
        if cut > 0 { parts.append("✂️\(cut)") }
        if other > 0 { parts.append("📍\(other)") }
        return parts.joined(separator: " · ")
    }
}

// MARK: Episode from the PBA app

struct EpisodeBanner: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        if let ep = model.episode {
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 8) {
                    Image(systemName: "film").foregroundStyle(.orange)
                    Text("Recording for \(ep.displayName)").bold()
                    Spacer()
                    Button("Done with this episode") { model.endEpisode() }
                        .disabled(model.isBusy)
                }
                Text("Takes save to this episode's Raw folder. Filming on the phones? When you stop, AirDrop both phone videos to this Mac and press Make clips: Take One finds them (Downloads is fine), lines them up with the clap and puts the clips in the episode's Clips folder, where the PBA app shows them.")
                    .font(.callout).foregroundStyle(.secondary)
                if !ep.cues.isEmpty {
                    CueCard(cues: ep.cues, index: min(model.cueIndex, ep.cues.count - 1))
                }
            }
            .padding(12)
            .background(RoundedRectangle(cornerRadius: 10).fill(Color.orange.opacity(0.12)))
        }
    }
}

struct CueCard: View {
    @EnvironmentObject var model: AppModel
    let cues: [EpisodeHandoff.Cue]
    let index: Int

    var body: some View {
        HStack(alignment: .center, spacing: 12) {
            Button { model.previousCue() } label: { Image(systemName: "chevron.left") }
                .disabled(index == 0)
            VStack(alignment: .leading, spacing: 3) {
                Text("Cue \(index + 1) of \(cues.count)").font(.caption).foregroundStyle(.secondary)
                Text(cues[index].title).font(.title3).bold()
                if let line = cues[index].line, !line.isEmpty {
                    Text(line).font(.callout).lineLimit(2)
                }
                if index + 1 < cues.count {
                    Text("Next: \(cues[index + 1].title)").font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer()
            Button("Next cue") { model.nextCue() }
                .disabled(index + 1 >= cues.count)
                .help("Moves to the next cue. While recording, it also marks the spot for the edit.")
        }
    }
}
