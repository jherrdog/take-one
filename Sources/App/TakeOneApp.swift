import SwiftUI

@main
struct TakeOneApp: App {
    @StateObject private var model = AppModel()

    var body: some Scene {
        Window("Take One", id: "main") {
            MainView()
                .environmentObject(model)
        }
        .defaultSize(width: 1100, height: 760)

        MenuBarExtra {
            MenuBarContent().environmentObject(model)
        } label: {
            MenuBarLabel().environmentObject(model)
        }
    }
}

struct MenuBarLabel: View {
    @EnvironmentObject var model: AppModel
    var body: some View {
        if model.isRecording {
            HStack(spacing: 3) {
                Image(systemName: "record.circle.fill")
                Text(Timecode.short(model.elapsed)).monospacedDigit()
            }
        } else {
            Image(systemName: "record.circle")
        }
    }
}

struct MenuBarContent: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Button(model.isRecording ? "Stop recording" : "Start recording") { model.toggleRecording() }
            .keyboardShortcut("r", modifiers: [.control, .option, .command])
        if model.isRecording {
            Divider()
            Button("✅ Good bit") { model.addMarker(.good) }
                .keyboardShortcut("g", modifiers: [.control, .option, .command])
            Button("✂️ Cut this") { model.addMarker(.cut) }
                .keyboardShortcut("x", modifiers: [.control, .option, .command])
            Button("📍 Marker") { model.addMarker(.note) }
                .keyboardShortcut("m", modifiers: [.control, .option, .command])
            if model.episode != nil {
                Button("➡️ Next cue") { model.nextCue() }
            }
        }
        Divider()
        if let last = model.takes.first {
            Button("Open last take in editor") { model.openInEditor(last) }
            Button("Show last take in Finder") { model.showInFinder(last) }
            Divider()
        }
        Button("Show Take One window") {
            openWindow(id: "main")
            NSApp.activate(ignoringOtherApps: true)
        }
        Button("Check for updates") { Updater.shared.checkNow() }
        Button("Quit Take One") { NSApp.terminate(nil) }
            .keyboardShortcut("q")
    }
}
