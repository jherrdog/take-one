import AVFoundation
import CoreGraphics

/// Makes preview.mp4: screen + camera picture-in-picture + all audio, 1080p H.264.
/// Handy for a quick look or a rough share; the real edit uses the separate tracks.
enum PreviewExporter {
    enum Failure: LocalizedError {
        case noScreenTrack, cannotCreate, failed(String)
        var errorDescription: String? {
            switch self {
            case .noScreenTrack: return "The screen recording has no video."
            case .cannotCreate: return "Couldn't set up the preview export."
            case .failed(let s): return "Preview export failed: \(s)"
            }
        }
    }

    static func export(screen: URL, camera: URL?, audio: [URL], to output: URL, fps: Int) async throws {
        let comp = AVMutableComposition()
        let screenAsset = AVURLAsset(url: screen)
        guard let screenSrc = try await screenAsset.loadTracks(withMediaType: .video).first else { throw Failure.noScreenTrack }
        let duration = try await screenAsset.load(.duration)
        guard duration.seconds > 0 else { throw Failure.noScreenTrack }
        let range = CMTimeRange(start: .zero, duration: duration)

        guard let screenTrack = comp.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid) else { throw Failure.cannotCreate }
        try screenTrack.insertTimeRange(range, of: screenSrc, at: .zero)

        let render = CGSize(width: 1920, height: 1080)
        let screenSize = try await screenSrc.load(.naturalSize)
        let s = min(render.width / screenSize.width, render.height / screenSize.height)
        let screenTransform = CGAffineTransform(scaleX: s, y: s)
            .concatenating(CGAffineTransform(translationX: (render.width - screenSize.width * s) / 2,
                                             y: (render.height - screenSize.height * s) / 2))
        let screenLayer = AVMutableVideoCompositionLayerInstruction(assetTrack: screenTrack)
        screenLayer.setTransform(screenTransform, at: .zero)
        var layers: [AVMutableVideoCompositionLayerInstruction] = [screenLayer]

        if let camera = camera {
            let camAsset = AVURLAsset(url: camera)
            if let camSrc = try await camAsset.loadTracks(withMediaType: .video).first,
               let camTrack = comp.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid) {
                let camDuration = try await camAsset.load(.duration)
                try camTrack.insertTimeRange(CMTimeRange(start: .zero, duration: min(camDuration, duration)), of: camSrc, at: .zero)
                let camSize = try await camSrc.load(.naturalSize)
                let targetWidth = render.width * 0.26
                let cs = targetWidth / max(camSize.width, 1)
                let margin: CGFloat = 36
                let x = render.width - camSize.width * cs - margin
                let y = render.height - camSize.height * cs - margin
                let camLayer = AVMutableVideoCompositionLayerInstruction(assetTrack: camTrack)
                camLayer.setTransform(CGAffineTransform(scaleX: cs, y: cs).concatenating(CGAffineTransform(translationX: x, y: y)), at: .zero)
                layers.insert(camLayer, at: 0) // first = on top
            }
        }

        for url in audio {
            let a = AVURLAsset(url: url)
            guard let src = try await a.loadTracks(withMediaType: .audio).first,
                  let t = comp.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid) else { continue }
            let d = try await a.load(.duration)
            try t.insertTimeRange(CMTimeRange(start: .zero, duration: min(d, duration)), of: src, at: .zero)
        }

        let instruction = AVMutableVideoCompositionInstruction()
        instruction.timeRange = range
        instruction.layerInstructions = layers
        let video = AVMutableVideoComposition()
        video.renderSize = render
        video.frameDuration = CMTime(value: 1, timescale: CMTimeScale(min(fps, 60)))
        video.instructions = [instruction]

        try? FileManager.default.removeItem(at: output)
        guard let export = AVAssetExportSession(asset: comp, presetName: AVAssetExportPreset1920x1080) else { throw Failure.cannotCreate }
        export.outputURL = output
        export.outputFileType = .mp4
        export.videoComposition = video
        export.shouldOptimizeForNetworkUse = true

        await withCheckedContinuation { (cont: CheckedContinuation<Void, Never>) in
            export.exportAsynchronously { cont.resume() }
        }
        if export.status != .completed {
            throw Failure.failed(export.error?.localizedDescription ?? "status \(export.status.rawValue)")
        }
    }
}
