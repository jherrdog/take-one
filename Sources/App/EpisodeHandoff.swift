import Foundation

/// An episode handed over by the PBA app's "Record with Take One" button.
/// The PBA app writes ~/Library/Application Support/Take One/episode.json, then opens Take One,
/// which reads the file (and removes it) when it launches or comes to the front.
struct EpisodeHandoff: Codable, Equatable {
    struct Cue: Codable, Equatable, Hashable {
        var title: String
        var line: String?
    }

    var id: String
    var number: Int?
    var label: String?
    var title: String
    var folder: String
    var raw: String
    var clips: String
    var cues: [Cue]

    var displayName: String {
        [label, title].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")
    }
    var rawURL: URL { URL(fileURLWithPath: raw, isDirectory: true) }
    var clipsURL: URL { URL(fileURLWithPath: clips, isDirectory: true) }

    static var inbox: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Take One/episode.json")
    }

    /// Reads and removes a waiting handoff, if there is one.
    static func take() -> EpisodeHandoff? {
        let url = inbox
        guard let data = try? Data(contentsOf: url) else { return nil }
        try? FileManager.default.removeItem(at: url)
        return try? JSONDecoder().decode(EpisodeHandoff.self, from: data)
    }
}
