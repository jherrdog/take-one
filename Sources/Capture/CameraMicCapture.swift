import AVFoundation
import CoreMedia

/// Camera + microphone through one AVCaptureSession. Runs whenever a camera or mic is
/// chosen (so the preview and level meter are live); recording just taps the buffers.
final class CameraMicCapture: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate, AVCaptureAudioDataOutputSampleBufferDelegate {
    let session = AVCaptureSession()
    private let sessionQueue = DispatchQueue(label: "takeone.capture.session")
    private let videoQueue = DispatchQueue(label: "takeone.capture.video", qos: .userInteractive)
    private let audioQueue = DispatchQueue(label: "takeone.capture.audio", qos: .userInteractive)
    private let videoOut = AVCaptureVideoDataOutput()
    private let audioOut = AVCaptureAudioDataOutput()

    /// Camera frames with host-clock timestamps.
    var onVideo: ((CVPixelBuffer, CMTime) -> Void)?
    /// Mic buffers (mono, 48 kHz float) with host-clock timestamps.
    var onAudio: ((CMSampleBuffer) -> Void)?

    private(set) var cameraSize: (width: Int, height: Int)?
    private(set) var cameraFPS: Int = 30
    private(set) var hasMic = false

    static func cameras() -> [AVCaptureDevice] {
        AVCaptureDevice.DiscoverySession(
            deviceTypes: [.builtInWideAngleCamera, .external, .continuityCamera],
            mediaType: .video, position: .unspecified
        ).devices
    }

    static func microphones() -> [AVCaptureDevice] {
        AVCaptureDevice.DiscoverySession(
            deviceTypes: [.microphone, .external],
            mediaType: .audio, position: .unspecified
        ).devices
    }

    /// Reconfigure inputs. Pass nil to turn a device off. The completion gets, in plain words,
    /// any chosen device that couldn't be turned on (empty when all is well).
    func configure(cameraID: String?, micID: String?, completion: @escaping ([String]) -> Void) {
        sessionQueue.async {
            self.session.beginConfiguration()
            for input in self.session.inputs { self.session.removeInput(input) }
            for output in self.session.outputs { self.session.removeOutput(output) }
            self.cameraSize = nil
            self.hasMic = false
            var problems: [String] = []

            /// The chosen device's input, or nil with the reason added to problems.
            func openInput(_ id: String?, _ what: String) -> (AVCaptureDevice, AVCaptureDeviceInput)? {
                guard let id else { return nil }
                guard let device = AVCaptureDevice(uniqueID: id) else {
                    problems.append("The \(what) isn't connected, so Take One will record without it.")
                    return nil
                }
                do {
                    let input = try AVCaptureDeviceInput(device: device)
                    if self.session.canAddInput(input) { return (device, input) }
                    problems.append("The \(what) (\(device.localizedName)) couldn't be turned on, so Take One will record without it.")
                } catch {
                    problems.append("The \(what) (\(device.localizedName)) couldn't be turned on: \(error.localizedDescription) Take One will record without it.")
                }
                return nil
            }

            if case let (cam, input)? = openInput(cameraID, "camera") {
                self.session.addInput(input)
                self.pickBestFormat(cam)
                self.videoOut.videoSettings = [
                    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
                ]
                self.videoOut.alwaysDiscardsLateVideoFrames = true
                self.videoOut.setSampleBufferDelegate(self, queue: self.videoQueue)
                if self.session.canAddOutput(self.videoOut) {
                    self.session.addOutput(self.videoOut)
                    let dims = CMVideoFormatDescriptionGetDimensions(cam.activeFormat.formatDescription)
                    self.cameraSize = (Int(dims.width) & ~1, Int(dims.height) & ~1)
                }
            }

            if case let (_, input)? = openInput(micID, "microphone") {
                self.session.addInput(input)
                var layout = AudioChannelLayout()
                layout.mChannelLayoutTag = kAudioChannelLayoutTag_Mono
                self.audioOut.audioSettings = [
                    AVFormatIDKey: kAudioFormatLinearPCM,
                    AVSampleRateKey: 48_000,
                    AVNumberOfChannelsKey: 1,
                    AVLinearPCMBitDepthKey: 32,
                    AVLinearPCMIsFloatKey: true,
                    AVLinearPCMIsBigEndianKey: false,
                    AVLinearPCMIsNonInterleaved: false,
                    AVChannelLayoutKey: Data(bytes: &layout, count: MemoryLayout<AudioChannelLayout>.size),
                ]
                self.audioOut.setSampleBufferDelegate(self, queue: self.audioQueue)
                if self.session.canAddOutput(self.audioOut) {
                    self.session.addOutput(self.audioOut)
                    self.hasMic = true
                }
            }
            self.session.commitConfiguration()

            let wantsRunning = !self.session.inputs.isEmpty
            if wantsRunning && !self.session.isRunning { self.session.startRunning() }
            if !wantsRunning && self.session.isRunning { self.session.stopRunning() }
            DispatchQueue.main.async { completion(problems) }
        }
    }

    /// Mic level in dBFS (roughly -60...0), for the meter.
    var micLevel: Float {
        guard hasMic, let channel = audioOut.connections.first?.audioChannels.first else { return -160 }
        return channel.averagePowerLevel
    }

    /// Prefer 1080p at 30 fps; otherwise the largest format up to 1080p.
    private func pickBestFormat(_ cam: AVCaptureDevice) {
        func dims(_ f: AVCaptureDevice.Format) -> CMVideoDimensions { CMVideoFormatDescriptionGetDimensions(f.formatDescription) }
        let supports30 = { (f: AVCaptureDevice.Format) in f.videoSupportedFrameRateRanges.contains { $0.minFrameRate <= 30 && $0.maxFrameRate >= 30 } }
        let candidates = cam.formats.filter { dims($0).width <= 1920 && dims($0).height <= 1080 }
        let best = candidates.first { dims($0).width == 1920 && dims($0).height == 1080 && supports30($0) }
            ?? candidates.max { Int(dims($0).width) * Int(dims($0).height) < Int(dims($1).width) * Int(dims($1).height) }
        guard let format = best, (try? cam.lockForConfiguration()) != nil else { return }
        cam.activeFormat = format
        if supports30(format) {
            cam.activeVideoMinFrameDuration = CMTime(value: 1, timescale: 30)
            cam.activeVideoMaxFrameDuration = CMTime(value: 1, timescale: 30)
            cameraFPS = 30
        } else if let r = format.videoSupportedFrameRateRanges.first {
            cameraFPS = max(1, Int(r.maxFrameRate.rounded()))
        }
        cam.unlockForConfiguration()
    }

    // MARK: Delegates

    func captureOutput(_ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer, from connection: AVCaptureConnection) {
        let clock = session.synchronizationClock
        if output === videoOut {
            guard let pb = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
            var pts = CMSampleBufferGetPresentationTimeStamp(sampleBuffer)
            if let clock = clock { pts = CMSyncConvertTime(pts, from: clock, to: HostClock.clock) }
            onVideo?(pb, pts)
        } else if output === audioOut {
            guard let retimed = retimeToHost(sampleBuffer, from: clock) else { return }
            onAudio?(retimed)
        }
    }
}
