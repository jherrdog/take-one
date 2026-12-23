// Audio sync self-test: writes 3 s of tone to a .wav while acting out a busy Mac (the writer refuses
// audio for a moment), then checks the file is still exactly 3 s long, so nothing after the busy
// moment slid out of sync, and that the lost sound is counted for the after-take report.
import AVFoundation
import CoreMedia

func toneBuffer(frames: Int, at pts: CMTime) -> CMSampleBuffer {
    var asbd = AudioStreamBasicDescription(
        mSampleRate: 48_000, mFormatID: kAudioFormatLinearPCM,
        mFormatFlags: kAudioFormatFlagIsSignedInteger | kAudioFormatFlagIsPacked,
        mBytesPerPacket: 2, mFramesPerPacket: 1, mBytesPerFrame: 2, mChannelsPerFrame: 1,
        mBitsPerChannel: 16, mReserved: 0)
    var fmt: CMAudioFormatDescription?
    CMAudioFormatDescriptionCreate(allocator: nil, asbd: &asbd, layoutSize: 0, layout: nil,
                                   magicCookieSize: 0, magicCookie: nil, extensions: nil, formatDescriptionOut: &fmt)
    var block: CMBlockBuffer?
    let bytes = frames * 2
    CMBlockBufferCreateWithMemoryBlock(allocator: nil, memoryBlock: nil, blockLength: bytes, blockAllocator: nil,
                                       customBlockSource: nil, offsetToData: 0, dataLength: bytes, flags: 0, blockBufferOut: &block)
    var samples = (0..<frames).map { Int16(sin(Double($0) * 0.06) * 8000) }
    CMBlockBufferReplaceDataBytes(with: &samples, blockBuffer: block!, offsetIntoDestination: 0, dataLength: bytes)
    var sb: CMSampleBuffer?
    CMAudioSampleBufferCreateReadyWithPacketDescriptions(allocator: nil, dataBuffer: block!, formatDescription: fmt!,
                                                        sampleCount: frames, presentationTimeStamp: pts,
                                                        packetDescriptions: nil, sampleBufferOut: &sb)
    return sb!
}

@main
struct AudioSelfTest {
    static func main() async throws {
        let url = URL(fileURLWithPath: CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "/tmp/audio-selftest.wav")
        try? FileManager.default.removeItem(at: url)
        let w = try AudioFileWriter(url: url, channels: 1, label: "test")
        let start = CMTime(value: 0, timescale: 48_000)
        w.begin(at: start)
        var busy = false
        let realReady = w.ready
        w.ready = { busy ? false : realReady() }
        let chunk = 4800                    // 0.1 s per buffer, 30 buffers = 3 s
        for i in 0..<30 {
            let done = DispatchSemaphore(value: 0)
            w.queue.async { busy = (i == 10 || i == 11); done.signal() }   // busy for 0.2 s
            done.wait()
            w.append(toneBuffer(frames: chunk, at: CMTime(value: CMTimeValue(i * chunk), timescale: 48_000)))
        }
        await w.finish(at: CMTime(value: CMTimeValue(30 * chunk), timescale: 48_000))
        let file = try AVAudioFile(forReading: url)
        let seconds = Double(file.length) / file.fileFormat.sampleRate
        print("length \(file.length) frames (\(seconds) s), lost \(w.framesLost) frames")
        guard file.length == 30 * chunk else { print("✗ length changed: audio after the busy moment is out of sync"); exit(1) }
        guard w.framesLost == 2 * chunk else { print("✗ expected 9600 lost frames to be reported"); exit(1) }
        print("✓ Audio stays in sync when the Mac is busy, and the lost sound is reported")
    }
}
