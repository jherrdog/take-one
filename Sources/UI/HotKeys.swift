import Carbon.HIToolbox
import Foundation

/// System-wide hotkeys (work while you're in Xcode, Safari, anywhere) with no
/// Accessibility permission needed. All use Control + Option + Command.
final class HotKeys {
    static let shared = HotKeys()

    enum Action: UInt32, CaseIterable {
        case toggleRecording = 1
        case goodBit = 2
        case cutThis = 3
        case marker = 4

        var keyCode: UInt32 {
            switch self {
            case .toggleRecording: return UInt32(kVK_ANSI_R)
            case .goodBit: return UInt32(kVK_ANSI_G)
            case .cutThis: return UInt32(kVK_ANSI_X)
            case .marker: return UInt32(kVK_ANSI_M)
            }
        }

        var display: String {
            switch self {
            case .toggleRecording: return "⌃⌥⌘R"
            case .goodBit: return "⌃⌥⌘G"
            case .cutThis: return "⌃⌥⌘X"
            case .marker: return "⌃⌥⌘M"
            }
        }
    }

    private var refs: [EventHotKeyRef] = []
    private var handler: ((Action) -> Void)?
    private var installed = false

    func register(_ handler: @escaping (Action) -> Void) {
        self.handler = handler
        guard !installed else { return }
        installed = true

        var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, event, _ -> OSStatus in
            var hk = EventHotKeyID()
            let status = GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID),
                                           nil, MemoryLayout<EventHotKeyID>.size, nil, &hk)
            if status == noErr, let action = HotKeys.Action(rawValue: hk.id) {
                DispatchQueue.main.async { HotKeys.shared.handler?(action) }
            }
            return noErr
        }, 1, &spec, nil, nil)

        let modifiers = UInt32(cmdKey | optionKey | controlKey)
        for action in Action.allCases {
            var ref: EventHotKeyRef?
            let id = EventHotKeyID(signature: OSType(0x544B_4F4E), id: action.rawValue) // 'TKON'
            if RegisterEventHotKey(action.keyCode, modifiers, id, GetApplicationEventTarget(), 0, &ref) == noErr, let ref = ref {
                refs.append(ref)
            }
        }
    }
}
