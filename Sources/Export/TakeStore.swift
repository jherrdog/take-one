import Foundation

/// Where takes live on disk, and reading/writing their metadata.
enum TakeStore {
    static var defaultFolder: URL {
        let movies = FileManager.default.urls(for: .moviesDirectory, in: .userDomainMask).first
            ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Movies")
        // Everything for the show lives in one folder: Movies/Pastor Who Builds Apps.
        // Movies/Take One stays as a link to Recordings, so older paths keep working.
        let home = movies.appendingPathComponent("Pastor Who Builds Apps", isDirectory: true)
        let recordings = home.appendingPathComponent("Recordings", isDirectory: true)
        let old = movies.appendingPathComponent("Take One", isDirectory: true)
        let fm = FileManager.default
        if let kind = try? fm.attributesOfItem(atPath: old.path)[.type] as? FileAttributeType,
           kind == .typeDirectory,
           let items = try? fm.contentsOfDirectory(atPath: old.path),
           items.contains(where: { !$0.hasPrefix(".") }) {
            return old // a real Take One folder with recordings in it: keep using it
        }
        try? fm.createDirectory(at: recordings, withIntermediateDirectories: true)
        if (try? fm.attributesOfItem(atPath: old.path)) == nil {
            try? fm.createSymbolicLink(atPath: old.path, withDestinationPath: "Pastor Who Builds Apps/Recordings")
        }
        return recordings
    }

    static func newTakeFolder(in root: URL, date: Date = Date()) -> (url: URL, title: String) {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HH.mm.ss"
        let title = "Take \(f.string(from: date))"
        var url = root.appendingPathComponent(title, isDirectory: true)
        var n = 2
        while FileManager.default.fileExists(atPath: url.path) {
            url = root.appendingPathComponent("\(title) (\(n))", isDirectory: true)
            n += 1
        }
        return (url, url.lastPathComponent)
    }

    static func save(_ info: TakeInfo, in folder: URL) throws {
        let enc = JSONEncoder()
        enc.outputFormatting = [.prettyPrinted, .sortedKeys]
        enc.dateEncodingStrategy = .iso8601
        try enc.encode(info).write(to: folder.appendingPathComponent("take.json"))
    }

    static func list(in root: URL) -> [TakeInfo] {
        let fm = FileManager.default
        guard let items = try? fm.contentsOfDirectory(at: root, includingPropertiesForKeys: nil) else { return [] }
        let dec = JSONDecoder()
        dec.dateDecodingStrategy = .iso8601
        return items.compactMap { dir in
            guard let data = try? Data(contentsOf: dir.appendingPathComponent("take.json")),
                  var info = try? dec.decode(TakeInfo.self, from: data) else { return nil }
            info.folderName = dir.lastPathComponent // survives renames in Finder
            return info
        }
        .sorted { $0.date > $1.date }
    }

    /// Writes take.json, markers.csv and the FCPXML for a finished take.
    static func writeSidecars(info: TakeInfo, folder: URL, micChannels: Int = 1) throws {
        try save(info, in: folder)
        try MarkerList.csv(info.markers, fps: info.fps)
            .write(to: folder.appendingPathComponent("markers.csv"), atomically: true, encoding: .utf8)

        let builder = FCPXMLBuilder(
            title: info.title,
            fps: info.fps,
            duration: info.duration,
            screen: .init(url: folder.appendingPathComponent(info.screenFile), width: info.screenWidth, height: info.screenHeight, fps: info.fps),
            camera: info.cameraFile.map {
                .init(url: folder.appendingPathComponent($0), width: info.cameraWidth ?? 1920, height: info.cameraHeight ?? 1080, fps: info.cameraFPS ?? 30)
            },
            mic: info.micFile.map { .init(url: folder.appendingPathComponent($0), channels: micChannels) },
            systemAudio: info.systemAudioFile.map { .init(url: folder.appendingPathComponent($0), channels: 2) },
            markers: info.markers)
        try builder.xml().write(to: folder.appendingPathComponent(info.fcpxmlFile), atomically: true, encoding: .utf8)
    }
}
