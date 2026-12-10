import Foundation

/// An episode handed over by the PBA app's "Record with Take One" button.
/// The PBA app writes ~/Library/Application Support/Take One/episode.json, then opens Take One,
/// which reads the file (and removes it) when it launches or comes to the front.
struct EpisodeHandoff: Codable, Equatable {
    struct Cue: Codable, Equatable, Hashable {
        var title: String
        var line: String?
        enum CodingKeys: String, CodingKey { case title, line }
    }

    var id: String
    var number: Int?
    var label: String?
    var title: String
    var folder: String
    var raw: String
    var clips: String
    var cues: [Cue]

    init(id: String, number: Int?, label: String?, title: String, folder: String, raw: String, clips: String, cues: [Cue]) {
        (self.id, self.number, self.label, self.title, self.folder, self.raw, self.clips, self.cues) =
            (id, number, label, title, folder, raw, clips, cues)
    }

    /// Forgiving: the PBA app is a web page, so a number may come as text and a field may be missing.
    /// Only the folders are a must.
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        folder = try c.decode(String.self, forKey: .folder)
        raw = (try? c.decode(String.self, forKey: .raw)) ?? (folder as NSString).appendingPathComponent("Raw")
        clips = (try? c.decode(String.self, forKey: .clips)) ?? (folder as NSString).appendingPathComponent("Clips")
        id = (try? c.decode(String.self, forKey: .id)) ?? (folder as NSString).lastPathComponent
        if let n = try? c.decode(Int.self, forKey: .number) { number = n }
        else if let t = try? c.decode(String.self, forKey: .number) { number = Int(t) }
        else { number = nil }
        label = try? c.decode(String.self, forKey: .label)
        title = (try? c.decode(String.self, forKey: .title)) ?? ""
        cues = ((try? c.decode([LossyCue].self, forKey: .cues)) ?? []).compactMap(\.cue)
    }

    private struct LossyCue: Decodable {
        var cue: Cue?
        init(from decoder: Decoder) throws {
            let c = try? decoder.container(keyedBy: Cue.CodingKeys.self)
            let t = (try? c?.decode(String.self, forKey: .title)) ?? nil
            let l = (try? c?.decode(String.self, forKey: .line)) ?? nil
            cue = (t?.isEmpty == false || l?.isEmpty == false) ? Cue(title: t ?? "", line: l) : nil
        }
    }

    var displayName: String {
        [label, title].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")
    }
    var rawURL: URL { URL(fileURLWithPath: raw, isDirectory: true) }
    var clipsURL: URL { URL(fileURLWithPath: clips, isDirectory: true) }

    static var inbox: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Take One/episode.json")
    }

    enum Problem: Error { case unreadable(String) }

    /// Reads and removes a waiting handoff, if there is one. Throws when there is one but it can't be read,
    /// so Take One can say so instead of silently doing nothing.
    static func take() throws -> EpisodeHandoff? {
        let url = inbox
        guard let data = try? Data(contentsOf: url) else { return nil }
        // The background helper files AirDropped phone videos into this episode: keep where it is.
        try? data.write(to: url.deletingLastPathComponent().appendingPathComponent("episode-current.json"))
        try? FileManager.default.removeItem(at: url)
        do {
            return try JSONDecoder().decode(EpisodeHandoff.self, from: data)
        } catch {
            throw Problem.unreadable(error.localizedDescription)
        }
    }
}
