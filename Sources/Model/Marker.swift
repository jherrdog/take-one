import Foundation

/// A marker dropped while recording. `time` is seconds from the start of the take.
struct Marker: Codable, Identifiable, Hashable {
    enum Kind: String, Codable, CaseIterable {
        case good   // "Good bit"
        case cut    // "Cut this"
        case note   // plain marker

        var label: String {
            switch self {
            case .good: return "Good bit"
            case .cut: return "Cut this"
            case .note: return "Marker"
            }
        }

        var emoji: String {
            switch self {
            case .good: return "✅"
            case .cut: return "✂️"
            case .note: return "📍"
            }
        }
    }

    var id = UUID()
    var kind: Kind
    var time: Double
    /// The episode cue this marker starts (set when recording for a PBA app episode).
    var title: String? = nil

    /// What the edit shows for this marker: the episode cue's name ("Cue: Who Zach was"), else the kind.
    var displayName: String {
        if let t = title?.trimmingCharacters(in: .whitespaces), !t.isEmpty { return "Cue: \(t)" }
        return kind.label
    }
}

/// Everything we know about a finished take. Saved as take.json in the take folder.
struct TakeInfo: Codable, Identifiable, Hashable {
    var id: String { folderName }
    var folderName: String
    var title: String
    var date: Date
    var duration: Double
    var fps: Int
    var screenFile: String
    var screenWidth: Int
    var screenHeight: Int
    var cameraFile: String?
    var cameraWidth: Int?
    var cameraHeight: Int?
    var cameraFPS: Int?
    var micFile: String?
    var systemAudioFile: String?
    var fcpxmlFile: String
    var previewFile: String?
    var markers: [Marker]
}

enum Timecode {
    /// 75.5 -> "01:15.50" style for UI; HH:MM:SS for long takes.
    static func short(_ seconds: Double) -> String {
        let s = max(0, seconds)
        let total = Int(s)
        let h = total / 3600, m = (total % 3600) / 60, sec = total % 60
        if h > 0 { return String(format: "%d:%02d:%02d", h, m, sec) }
        return String(format: "%02d:%02d", m, sec)
    }

    /// HH:MM:SS:FF at the given frame rate.
    static func smpte(_ seconds: Double, fps: Int) -> String {
        let frames = Int((max(0, seconds) * Double(fps)).rounded())
        let ff = frames % fps
        let totalSec = frames / fps
        return String(format: "%02d:%02d:%02d:%02d", totalSec / 3600, (totalSec % 3600) / 60, totalSec % 60, ff)
    }
}
