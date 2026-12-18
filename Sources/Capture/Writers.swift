import AVFoundation
import CoreMedia
import CoreVideo

enum HostClock {
    static var clock: CMClock { CMClockGetHostTimeClock() }
    static var now: CMTime { CMClockGetTime(CMClockGetHostTimeClock()) }
}

enum VideoQuality: String, CaseIterable, Identifiable {
    case hevc      // small files, great quality
    case prores    // ProRes 422 LT: big files, smoothest editing

    var id: String { rawValue }
    var label: String {
        switch self {
        case .hevc: return "HEVC (smaller files)"
        case .prores: return "ProRes 422 LT (smoothest editing, big files)"
        }
    }
}

enum WriterError: LocalizedError {
    case cannotStart(String)
    var errorDescription: String? {
        switch self {
        case .cannotStart(let s): return "Couldn't start writing \(s)"
        }
    }
}

/// Writes one video track to a .mov. All calls are serialized on `queue`.
final class VideoFileWriter {
    let queue: DispatchQueue
    let url: URL
    private let writer: AVAssetWriter
    private let input: AVAssetWriterInput
    private let adaptor: AVAssetWriterInputPixelBufferAdaptor
    private var startTime: CMTime?
    private var lastPTS: CMTime = .negativeInfinity
    private var finished = false
    private(set) var framesWritten = 0
    private(set) var framesDropped = 0

    init(url: URL, width: Int, height: Int, fps: Int, quality: VideoQuality, label: String) throws {
        self.url = url
        self.queue = DispatchQueue(label: "takeone.writer.\(label)", qos: .userInteractive)
        writer = try AVAssetWriter(outputURL: url, fileType: .mov)

        var settings: [String: Any] = [
            AVVideoWidthKey: width,
            AVVideoHeightKey: height,
            AVVideoColorPropertiesKey: [
                AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2,
                AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2,
                AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2,
            ],
        ]
        switch quality {
        case .prores:
            settings[AVVideoCodecKey] = AVVideoCodecType.proRes422LT
        case .hevc:
            // Screen content compresses well; ~0.08 bits per pixel per frame keeps text crisp.
            let bitrate = min(max(Double(width * height * fps) * 0.08, 12_000_000), 150_000_000)
            settings[AVVideoCodecKey] = AVVideoCodecType.hevc
            settings[AVVideoCompressionPropertiesKey] = [
                AVVideoAverageBitRateKey: Int(bitrate),
                AVVideoExpectedSourceFrameRateKey: fps,
                AVVideoMaxKeyFrameIntervalKey: fps, // a keyframe every second: snappy scrubbing
                AVVideoAllowFrameReorderingKey: false,
            ]
        }
        input = AVAssetWriterInput(mediaType: .video, outputSettings: settings)
        input.expectsMediaDataInRealTime = true
        adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: nil)
        guard writer.canAdd(input) else { throw WriterError.cannotStart(url.lastPathComponent) }
        writer.add(input)
        guard writer.startWriting() else {
            throw WriterError.cannotStart("\(url.lastPathComponent): \(writer.error?.localizedDescription ?? "unknown error")")
        }
    }

    /// Call on `queue`. Everything before `t` is ignored.
    func begin(at t: CMTime) {
        startTime = t
        writer.startSession(atSourceTime: t)
    }

    /// Call on `queue`.
    func append(_ pixelBuffer: CVPixelBuffer, at pts: CMTime) {
        guard !finished, let start = startTime, writer.status == .writing else { return }
        guard pts >= start, pts > lastPTS else { return }
        if input.isReadyForMoreMediaData, adaptor.append(pixelBuffer, withPresentationTime: pts) {
            lastPTS = pts
            framesWritten += 1
        } else {
            framesDropped += 1
        }
    }

    var status: AVAssetWriter.Status { writer.status }
    var error: Error? { writer.error }

    func finish(at end: CMTime) async {
        await withCheckedContinuation { (cont: CheckedContinuation<Void, Never>) in
            queue.async {
                guard !self.finished else { cont.resume(); return }
                self.finished = true
                guard self.writer.status == .writing else { cont.resume(); return }
                if self.startTime == nil { self.writer.startSession(atSourceTime: end) }
                self.input.markAsFinished()
                self.writer.endSession(atSourceTime: max(end, self.startTime ?? end))
                self.writer.finishWriting { cont.resume() }
            }
        }
    }

    /// Stop writing and throw the file away (used if a recording is cancelled).
    func cancel() {
        queue.async {
            self.finished = true
            if self.writer.status == .writing { self.writer.cancelWriting() }
        }
    }
}

/// Writes one audio track to a 48 kHz / 24-bit .wav that starts exactly at the take's
/// start time and ends exactly at its end time. Gaps are filled with silence and drift
/// between the audio device clock and the system clock is corrected (keeps sync
/// within ~15 ms on long takes). All calls are serialized on `queue`.
final class AudioFileWriter {
    let queue: DispatchQueue
    let url: URL
    let channels: Int
    private let writer: AVAssetWriter
    private let input: AVAssetWriterInput
    private var startTime: CMTime?
    private var nextPTS: CMTime?
    private var template: CMSampleBuffer?
    private var finished = false
    private let sampleRate: Double = 48_000
    private(set) var silencePadded = 0
    private(set) var framesTrimmed = 0
    /// Audio frames the writer was too busy to take. Sync is kept (the gap is filled with silence
    /// once it's ready again), but that much sound is missing, so it's reported after the take.
    private(set) var framesLost = 0
    /// Whether the writer can take more audio. Only the self-test replaces it (to act out a busy Mac).
    lazy var ready: () -> Bool = { [unowned self] in self.input.isReadyForMoreMediaData }

    init(url: URL, channels: Int, label: String) throws {
        self.url = url
        self.channels = channels
        self.queue = DispatchQueue(label: "takeone.writer.\(label)", qos: .userInteractive)
        writer = try AVAssetWriter(outputURL: url, fileType: .wav)
        var layout = AudioChannelLayout()
        layout.mChannelLayoutTag = channels == 1 ? kAudioChannelLayoutTag_Mono : kAudioChannelLayoutTag_Stereo
        let settings: [String: Any] = [
            AVFormatIDKey: kAudioFormatLinearPCM,
            AVSampleRateKey: 48_000,
            AVNumberOfChannelsKey: channels,
            AVLinearPCMBitDepthKey: 24,
            AVLinearPCMIsFloatKey: false,
            AVLinearPCMIsBigEndianKey: false,
            AVLinearPCMIsNonInterleaved: false,
            AVChannelLayoutKey: Data(bytes: &layout, count: MemoryLayout<AudioChannelLayout>.size),
        ]
        input = AVAssetWriterInput(mediaType: .audio, outputSettings: settings)
        input.expectsMediaDataInRealTime = true
        guard writer.canAdd(input) else { throw WriterError.cannotStart(url.lastPathComponent) }
        writer.add(input)
        guard writer.startWriting() else {
            throw WriterError.cannotStart("\(url.lastPathComponent): \(writer.error?.localizedDescription ?? "unknown error")")
        }
    }

    func begin(at t: CMTime) {
        queue.async {
            self.startTime = t
            self.nextPTS = t
            self.writer.startSession(atSourceTime: t)
        }
    }

    /// `buffer` must already be in host-clock time. Safe to call from any thread.
    func append(_ buffer: CMSampleBuffer) {
        queue.async { self.appendOnQueue(buffer) }
    }

    private func appendOnQueue(_ original: CMSampleBuffer) {
        guard !finished, let start = startTime, var expected = nextPTS, writer.status == .writing else { return }
        guard let rate = sampleRateOf(original) else { return }
        var buffer = original
        var pts = CMSampleBufferGetPresentationTimeStamp(buffer)
        var count = CMSampleBufferGetNumSamples(buffer)
        guard count > 0 else { return }
        let end = CMTimeAdd(pts, CMTime(value: CMTimeValue(count), timescale: CMTimeScale(rate)))
        if end <= start { return }   // entirely before the take started
        if template == nil { template = buffer }

        let tolerance = Int(rate * 0.015)
        let gap = Int((CMTimeGetSeconds(CMTimeSubtract(pts, expected)) * rate).rounded())

        if gap > tolerance {
            // Missing audio (or the device clock is running slow): fill with silence.
            let filled = appendSilence(frames: gap, at: expected, like: buffer)
            expected = CMTimeAdd(expected, CMTime(value: CMTimeValue(filled), timescale: CMTimeScale(rate)))
            if filled < gap { nextPTS = expected; framesLost += count; return }   // still busy: try again next buffer
        } else if gap < -tolerance || pts < start {
            // Overlap (device clock running fast, or buffer straddles the start): trim the head.
            let trim = min(-gap, count)
            if trim >= count { return }
            guard let sub = subBuffer(buffer, from: trim, count: count - trim) else { return }
            buffer = sub
            count -= trim
            framesTrimmed += trim
        }
        pts = expected
        if let retimed = retime(buffer, to: pts) { buffer = retimed }
        if write(buffer) {
            nextPTS = CMTimeAdd(expected, CMTime(value: CMTimeValue(count), timescale: CMTimeScale(rate)))
        } else {
            // Not written: leave nextPTS where it was, so the next buffer fills this hole with
            // silence instead of everything after it sliding earlier (out of sync).
            nextPTS = expected
            framesLost += count
        }
    }

    @discardableResult
    private func write(_ buffer: CMSampleBuffer) -> Bool {
        // Audio buffers are small; if the writer is momentarily busy, wait briefly instead
        // of dropping (a dropped audio buffer would shift everything after it).
        var spins = 0
        while !ready() && spins < 200 {
            usleep(1000)
            spins += 1
        }
        return ready() && input.append(buffer)
    }

    /// Returns how many frames of silence were really written (fewer if the writer stayed busy).
    @discardableResult
    private func appendSilence(frames: Int, at pts: CMTime, like model: CMSampleBuffer) -> Int {
        var remaining = frames
        var t = pts
        let rate = sampleRateOf(model) ?? sampleRate
        while remaining > 0 {
            let n = min(remaining, 4800)
            // Writer busy: stop here; the caller retries the rest with the next buffer.
            // (If silence can't even be made, skip it as before rather than retry forever.)
            if let s = makeSilence(like: model, frames: n, pts: t), !write(s) { break }
            silencePadded += n
            remaining -= n
            t = CMTimeAdd(t, CMTime(value: CMTimeValue(n), timescale: CMTimeScale(rate)))
        }
        return frames - remaining
    }

    func finish(at end: CMTime) async {
        await withCheckedContinuation { (cont: CheckedContinuation<Void, Never>) in
            queue.async {
                guard !self.finished else { cont.resume(); return }
                guard self.writer.status == .writing else { self.finished = true; cont.resume(); return }
                if self.startTime == nil { self.writer.startSession(atSourceTime: end); self.startTime = end; self.nextPTS = end }
                // Pad the tail with silence so the file runs right up to the end of the take.
                if let next = self.nextPTS, let model = self.template, let rate = self.sampleRateOf(model) {
                    let missing = Int((CMTimeGetSeconds(CMTimeSubtract(end, next)) * rate).rounded())
                    if missing > 0 { self.appendSilence(frames: missing, at: next, like: model) }
                }
                self.finished = true
                self.input.markAsFinished()
                self.writer.endSession(atSourceTime: end)
                self.writer.finishWriting { cont.resume() }
            }
        }
    }

    func cancel() {
        queue.async {
            self.finished = true
            if self.writer.status == .writing { self.writer.cancelWriting() }
        }
    }

    var status: AVAssetWriter.Status { writer.status }
    var error: Error? { writer.error }

    // MARK: Sample buffer helpers

    private func sampleRateOf(_ b: CMSampleBuffer) -> Double? {
        guard let fmt = CMSampleBufferGetFormatDescription(b),
              let asbd = CMAudioFormatDescriptionGetStreamBasicDescription(fmt)?.pointee,
              asbd.mSampleRate > 0 else { return nil }
        return asbd.mSampleRate
    }

    private func subBuffer(_ b: CMSampleBuffer, from: Int, count: Int) -> CMSampleBuffer? {
        var out: CMSampleBuffer?
        let status = CMSampleBufferCopySampleBufferForRange(
            allocator: kCFAllocatorDefault, sampleBuffer: b,
            sampleRange: CFRange(location: from, length: count), sampleBufferOut: &out)
        return status == noErr ? out : nil
    }

    private func retime(_ b: CMSampleBuffer, to pts: CMTime) -> CMSampleBuffer? {
        if CMSampleBufferGetPresentationTimeStamp(b) == pts { return b }
        var timing = CMSampleTimingInfo(duration: CMSampleBufferGetDuration(b), presentationTimeStamp: pts, decodeTimeStamp: .invalid)
        var out: CMSampleBuffer?
        let status = CMSampleBufferCreateCopyWithNewTiming(
            allocator: kCFAllocatorDefault, sampleBuffer: b, sampleTimingEntryCount: 1,
            sampleTimingArray: &timing, sampleBufferOut: &out)
        return status == noErr ? out : nil
    }
}

/// Builds a buffer of digital silence in the same PCM format as `model`.
func makeSilence(like model: CMSampleBuffer, frames: Int, pts: CMTime) -> CMSampleBuffer? {
    guard frames > 0,
          let fmt = CMSampleBufferGetFormatDescription(model),
          let asbd = CMAudioFormatDescriptionGetStreamBasicDescription(fmt)?.pointee,
          asbd.mFormatID == kAudioFormatLinearPCM, asbd.mBytesPerFrame > 0 else { return nil }
    let nonInterleaved = (asbd.mFormatFlags & kAudioFormatFlagIsNonInterleaved) != 0
    let planes = nonInterleaved ? Int(asbd.mChannelsPerFrame) : 1
    let length = Int(asbd.mBytesPerFrame) * frames * planes

    var block: CMBlockBuffer?
    guard CMBlockBufferCreateWithMemoryBlock(
        allocator: kCFAllocatorDefault, memoryBlock: nil, blockLength: length,
        blockAllocator: kCFAllocatorDefault, customBlockSource: nil, offsetToData: 0,
        dataLength: length, flags: kCMBlockBufferAssureMemoryNowFlag, blockBufferOut: &block) == noErr,
          let block = block else { return nil }
    CMBlockBufferFillDataBytes(with: 0, blockBuffer: block, offsetIntoDestination: 0, dataLength: length)

    var out: CMSampleBuffer?
    guard CMAudioSampleBufferCreateReadyWithPacketDescriptions(
        allocator: kCFAllocatorDefault, dataBuffer: block, formatDescription: fmt,
        sampleCount: frames, presentationTimeStamp: pts, packetDescriptions: nil,
        sampleBufferOut: &out) == noErr else { return nil }
    return out
}

/// Copies a sample buffer with its timestamps converted from `clock` to host time.
func retimeToHost(_ buffer: CMSampleBuffer, from clock: CMClock?) -> CMSampleBuffer? {
    guard let clock = clock else { return buffer }
    let host = HostClock.clock
    if CFEqual(clock, host) { return buffer }
    let pts = CMSyncConvertTime(CMSampleBufferGetPresentationTimeStamp(buffer), from: clock, to: host)
    var timing = CMSampleTimingInfo(duration: CMSampleBufferGetDuration(buffer), presentationTimeStamp: pts, decodeTimeStamp: .invalid)
    var out: CMSampleBuffer?
    let status = CMSampleBufferCreateCopyWithNewTiming(
        allocator: kCFAllocatorDefault, sampleBuffer: buffer, sampleTimingEntryCount: 1,
        sampleTimingArray: &timing, sampleBufferOut: &out)
    return status == noErr ? out : nil
}
