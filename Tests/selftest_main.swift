import Foundation

// Builds a sample FCPXML with every track type and markers, and prints it.
// CI validates the output against Apple's FCPXML 1.9 DTD.
@main
struct SelfTest {
    static func main() {
        let dir = URL(fileURLWithPath: "/Users/test/Movies/Take One/Take 2026-12-04 08.00.00 & friends", isDirectory: true)
        let b = FCPXMLBuilder(
            title: "Take 2026-12-04 08.00.00 & \"friends\"",
            fps: 60,
            duration: 125.37,
            screen: .init(url: dir.appendingPathComponent("screen.mov"), width: 3024, height: 1964, fps: 60),
            camera: .init(url: dir.appendingPathComponent("camera.mov"), width: 1920, height: 1080, fps: 30),
            mic: .init(url: dir.appendingPathComponent("mic.wav"), channels: 1),
            systemAudio: .init(url: dir.appendingPathComponent("system-audio.wav"), channels: 2),
            markers: [
                Marker(kind: .good, time: 12.5),
                Marker(kind: .cut, time: 40.01),
                Marker(kind: .note, time: 60, title: "Pitch an App & \"more\""),
                Marker(kind: .note, time: 125.36),
            ])
        print(b.xml(), terminator: "")
        FileHandle.standardError.write(MarkerList.csv(b.markers, fps: 60).data(using: .utf8)!)
    }
}
