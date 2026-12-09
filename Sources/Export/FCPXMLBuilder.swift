import Foundation

/// Builds an FCPXML 1.9 file for one take.
///
/// Timeline layout (Final Cut Pro / DaVinci Resolve):
///   - Screen recording on the primary storyline
///   - Camera as a connected clip above it, pre-placed as a picture-in-picture (bottom right)
///   - Mic as a connected audio clip (role: dialogue)
///   - System audio as a connected audio clip (role: effects)
///   - Markers on the screen clip: "Good bit" = completed to-do (green in FCP),
///     "Cut this" = to-do (red in FCP), plain markers = standard (blue in FCP)
///
/// Every file in a take starts at the same instant (the end of the countdown), so all
/// clips sit at offset 0 and line up exactly.
struct FCPXMLBuilder {
    struct VideoMedia {
        var url: URL
        var width: Int
        var height: Int
        var fps: Int
    }

    struct AudioMedia {
        var url: URL
        var channels: Int
        var sampleRate: Int = 48000
    }

    var title: String
    var fps: Int
    var duration: Double
    var screen: VideoMedia
    var camera: VideoMedia?
    var mic: AudioMedia?
    var systemAudio: AudioMedia?
    var markers: [Marker]

    static let version = "1.9"

    // MARK: Time helpers (everything is snapped to the timeline frame grid)

    private var timescale: Int { fps * 100 }

    private func frames(_ seconds: Double) -> Int {
        Int((max(0, seconds) * Double(fps)).rounded(.down))
    }

    private func time(frames f: Int) -> String {
        f == 0 ? "0s" : "\(f * 100)/\(timescale)s"
    }

    private func time(_ seconds: Double) -> String { time(frames: frames(seconds)) }

    private func frameDuration(_ rate: Int) -> String { "100/\(rate * 100)s" }

    /// Timeline size: 4K when the screen is big enough to benefit, otherwise 1080p.
    var timelineSize: (width: Int, height: Int) {
        screen.width >= 2560 ? (3840, 2160) : (1920, 1080)
    }

    private var timelineFormatName: String {
        let t = timelineSize
        return t.width == 3840 ? "FFVideoFormat3840x2160p\(fps)" : "FFVideoFormat1080p\(fps)"
    }

    // MARK: XML

    func xml() -> String {
        let total = max(1, frames(duration))
        let dur = time(frames: total)
        let tl = timelineSize

        var out = """
        <?xml version="1.0" encoding="UTF-8"?>
        <!DOCTYPE fcpxml>
        <fcpxml version="\(Self.version)">
          <resources>
            <format id="r1" name="\(timelineFormatName)" frameDuration="\(frameDuration(fps))" width="\(tl.width)" height="\(tl.height)" colorSpace="1-1-1 (Rec. 709)"/>
            <format id="r2" name="FFVideoFormatRateUndefined" frameDuration="\(frameDuration(screen.fps))" width="\(screen.width)" height="\(screen.height)" colorSpace="1-1-1 (Rec. 709)"/>

        """
        if let cam = camera {
            out += """
                <format id="r3" name="FFVideoFormatRateUndefined" frameDuration="\(frameDuration(cam.fps))" width="\(cam.width)" height="\(cam.height)" colorSpace="1-1-1 (Rec. 709)"/>

            """
        }
        out += asset(id: "a1", name: "Screen", format: "r2", hasVideo: true, audio: nil, url: screen.url, duration: dur)
        if let cam = camera {
            out += asset(id: "a2", name: "Camera", format: "r3", hasVideo: true, audio: nil, url: cam.url, duration: dur)
        }
        if let mic = mic {
            out += asset(id: "a3", name: "Mic", format: nil, hasVideo: false, audio: mic, url: mic.url, duration: dur)
        }
        if let sys = systemAudio {
            out += asset(id: "a4", name: "System Audio", format: nil, hasVideo: false, audio: sys, url: sys.url, duration: dur)
        }

        out += """
          </resources>
          <library>
            <event name="\(esc(title))">
              <project name="\(esc(title))">
                <sequence format="r1" duration="\(dur)" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">
                  <spine>
                    <asset-clip ref="a1" offset="0s" name="Screen" start="0s" duration="\(dur)" format="r2" tcFormat="NDF">

        """

        if camera != nil {
            // Picture-in-picture, bottom right. FCPXML positions are in percent of frame
            // height, with (0,0) at the center, so a 16:9 frame spans x = ±88.9, y = ±50.
            let scale = 0.28
            let halfW = 88.9 * scale, halfH = 50.0 * scale
            let margin = 3.0
            let x = 88.9 - halfW - margin
            let y = -50.0 + halfH + margin
            out += """
                          <asset-clip ref="a2" lane="1" offset="0s" name="Camera" start="0s" duration="\(dur)" format="r3" tcFormat="NDF">
                            <adjust-transform position="\(fmt(x)) \(fmt(y))" scale="\(fmt(scale)) \(fmt(scale))"/>
                          </asset-clip>

            """
        }
        if mic != nil {
            out += """
                          <asset-clip ref="a3" lane="-1" offset="0s" name="Mic" start="0s" duration="\(dur)" audioRole="dialogue"/>

            """
        }
        if systemAudio != nil {
            out += """
                          <asset-clip ref="a4" lane="-2" offset="0s" name="System Audio" start="0s" duration="\(dur)" audioRole="effects"/>

            """
        }

        for m in markers.sorted(by: { $0.time < $1.time }) {
            let f = min(frames(m.time), total - 1)
            let attrs: String
            switch m.kind {
            case .good: attrs = " completed=\"1\""
            case .cut: attrs = " completed=\"0\""
            case .note: attrs = ""
            }
            out += """
                          <marker start="\(time(frames: f))" duration="\(time(frames: 1))" value="\(esc(m.displayName))"\(attrs)/>

            """
        }

        out += """
                    </asset-clip>
                  </spine>
                </sequence>
              </project>
            </event>
          </library>
        </fcpxml>

        """
        return out
    }

    private func asset(id: String, name: String, format: String?, hasVideo: Bool, audio: AudioMedia?, url: URL, duration: String) -> String {
        var attrs = "id=\"\(id)\" name=\"\(esc(name))\" start=\"0s\" duration=\"\(duration)\""
        if hasVideo, let format = format {
            attrs += " hasVideo=\"1\" format=\"\(format)\" videoSources=\"1\""
        }
        if let a = audio {
            attrs += " hasAudio=\"1\" audioSources=\"1\" audioChannels=\"\(a.channels)\" audioRate=\"\(a.sampleRate)\""
        }
        return """
            <asset \(attrs)>
              <media-rep kind="original-media" src="\(esc(url.absoluteURL.absoluteString))"/>
            </asset>

        """
    }

    private func fmt(_ v: Double) -> String { String(format: "%.2f", v) }

    private func esc(_ s: String) -> String {
        var r = s
        r = r.replacingOccurrences(of: "&", with: "&amp;")
        r = r.replacingOccurrences(of: "<", with: "&lt;")
        r = r.replacingOccurrences(of: ">", with: "&gt;")
        r = r.replacingOccurrences(of: "\"", with: "&quot;")
        r = r.replacingOccurrences(of: "'", with: "&apos;")
        return r
    }
}

/// Plain-text marker list for the take folder (works with any editor, and easy to read).
enum MarkerList {
    static func csv(_ markers: [Marker], fps: Int) -> String {
        var s = "timecode,seconds,type,name\n"
        for m in markers.sorted(by: { $0.time < $1.time }) {
            let name = (m.title ?? "").replacingOccurrences(of: "\"", with: "\"\"")
            s += "\(Timecode.smpte(m.time, fps: fps)),\(String(format: "%.3f", m.time)),\(m.kind.label),\"\(name)\"\n"
        }
        return s
    }
}
