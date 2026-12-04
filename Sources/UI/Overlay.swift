import AppKit
import SwiftUI

/// Click-through floating panels for the countdown and marker toasts. They belong to
/// Take One, which is excluded from display recordings, so they never end up in the video.
@MainActor
final class Overlay {
    static let shared = Overlay()
    private var panel: NSPanel?
    private var hideWork: DispatchWorkItem?

    private func screen(for displayID: CGDirectDisplayID?) -> NSScreen {
        if let id = displayID, let s = NSScreen.screens.first(where: { $0.displayID == id }) { return s }
        return NSScreen.main ?? NSScreen.screens[0]
    }

    private func show<V: View>(_ view: V, size: CGSize, on displayID: CGDirectDisplayID?, position: (NSRect, CGSize) -> CGPoint, hideAfter: Double?) {
        hideWork?.cancel()
        let p = panel ?? {
            let p = NSPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
            p.level = .screenSaver
            p.isOpaque = false
            p.backgroundColor = .clear
            p.hasShadow = false
            p.ignoresMouseEvents = true
            p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
            p.isReleasedWhenClosed = false
            return p
        }()
        panel = p
        p.contentView = NSHostingView(rootView: view.frame(width: size.width, height: size.height))
        let frame = screen(for: displayID).visibleFrame
        let origin = position(frame, size)
        p.setFrame(NSRect(origin: origin, size: size), display: true)
        p.orderFrontRegardless()
        if let delay = hideAfter {
            let work = DispatchWorkItem { [weak self] in self?.hide() }
            hideWork = work
            DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
        }
    }

    func countdown(_ n: Int, on displayID: CGDirectDisplayID?) {
        let size = CGSize(width: 220, height: 220)
        show(CountdownView(number: n), size: size, on: displayID, position: { f, s in
            CGPoint(x: f.midX - s.width / 2, y: f.midY - s.height / 2)
        }, hideAfter: nil)
    }

    func toast(_ text: String, on displayID: CGDirectDisplayID?) {
        let size = CGSize(width: 260, height: 56)
        show(ToastView(text: text), size: size, on: displayID, position: { f, s in
            CGPoint(x: f.maxX - s.width - 24, y: f.maxY - s.height - 16)
        }, hideAfter: 1.2)
    }

    func hide() {
        hideWork?.cancel()
        panel?.orderOut(nil)
    }
}

private struct CountdownView: View {
    let number: Int
    var body: some View {
        ZStack {
            Circle().fill(Color.black.opacity(0.78))
            Circle().stroke(Color.red, lineWidth: 8).padding(4)
            Text("\(number)")
                .font(.system(size: 120, weight: .black, design: .rounded))
                .foregroundStyle(.white)
        }
    }
}

private struct ToastView: View {
    let text: String
    var body: some View {
        Text(text)
            .font(.system(size: 18, weight: .bold, design: .rounded))
            .foregroundStyle(.white)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(RoundedRectangle(cornerRadius: 14).fill(Color.black.opacity(0.82)))
    }
}
