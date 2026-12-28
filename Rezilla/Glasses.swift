import Foundation
import UIKit
import MWDATCore
import MWDATCamera
#if DEBUG
import MWDATMockDevice
#endif

@MainActor
final class Glasses {
    private var photo: Data?
    private var captureID = UUID()
    private let setupError: Error?
    private var previewSession: DeviceSession?
    private var previewCamera: Camera?
    private let previewTokens = ListenerTokenBag()
    #if DEBUG
    private var mocked = false
    private var mockedCamera: (any MockCameraKit)?
    private var mockCapturedImageURL: URL?
    #endif

    static let shared = Glasses()

    private init() {
        do { try Wearables.configure(); setupError = nil }
        catch {
            setupError = error
            #if DEBUG
            NSLog("REZILLA_WEARABLES_CONFIG_FAILED %@", String(describing: error))
            #endif
        }
    }

    func connect() async throws {
        if let setupError { throw setupError }
        if Wearables.shared.registrationState != .registered {
            try await Wearables.shared.startRegistration()
        }
    }

    #if DEBUG
    func simulate() throws {
        if let setupError { throw setupError }
        if mocked { return }
        guard let video = Bundle.main.url(forResource: "MockCamera", withExtension: "mp4"),
              let photo = Bundle.main.url(forResource: "MockItem", withExtension: "png") else {
            throw Issue("Mock camera fixtures are missing from the app bundle.")
        }
        let mockKit = MockDeviceKit.shared
        mockKit.enable()
        let device = try mockKit.pairGlasses(model: .rayBanMeta)
        device.powerOn()
        device.unfold()
        device.don()
        device.services.camera.setCameraFeed(fileURL: video)
        mockedCamera = device.services.camera
        device.services.camera.setCapturedImage(fileURL: mockCapturedImageURL ?? photo)
        mocked = true
        if let argument = ProcessInfo.processInfo.arguments.first(where: { $0.hasPrefix("--mock-photo-path=") }) {
            let path = String(argument.dropFirst("--mock-photo-path=".count))
            let url = path.hasPrefix("/") ? URL(fileURLWithPath: path) : FileManager.default.temporaryDirectory.appendingPathComponent(path)
            let data = try Data(contentsOf: url)
            try setMockCapturedImage(data)
        }
    }

    func setMockCapturedImage(_ data: Data) throws {
        if let setupError { throw setupError }
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("rezilla-mock-capture.jpg")
        try data.write(to: url, options: .atomic)
        mockCapturedImageURL = url
        mockedCamera?.setCapturedImage(fileURL: url)
    }
    #endif

    func startPreview(onFrame: @escaping (UIImage) -> Void) async throws {
        if let setupError { throw setupError }
        let kit = Wearables.shared
        #if DEBUG
        guard kit.registrationState == .registered || mocked else {
            throw Issue("Connect glasses or enable the simulated camera first.")
        }
        #else
        guard kit.registrationState == .registered else { throw Issue("Connect your glasses first.") }
        #endif
        if previewCamera != nil { return }
        let selector = AutoDeviceSelector(wearables: kit)
        try await waitUntil { selector.activeDevice != nil }
        let session = try kit.createSession(deviceSelector: selector)
        try session.start()
        previewSession = session
        do { try await waitUntil { session.state == .started } }
        catch { stopPreview(); throw error }
        do {
            #if DEBUG
            if !mocked {
                if try await kit.checkPermissionStatus(.camera) != .granted {
                    guard try await kit.requestPermission(.camera) == .granted else {
                        throw Issue("Allow camera access in Meta AI to preview the stream.")
                    }
                }
            }
            #else
            if try await kit.checkPermissionStatus(.camera) != .granted {
                guard try await kit.requestPermission(.camera) == .granted else {
                    throw Issue("Allow camera access in Meta AI to preview the stream.")
                }
            }
            #endif
        } catch { stopPreview(); throw error }
        guard let camera = try session.addCamera() else {
            stopPreview()
            throw Issue("Camera unavailable.")
        }
        previewCamera = camera
        previewTokens.clear()
        camera.stream.videoFramePublisher.listen { frame in
            guard let image = frame.makeUIImage() else { return }
            Task { @MainActor in onFrame(image) }
        }.store(in: previewTokens)
        camera.stream.start()
        do { try await waitUntil { camera.stream.state == .streaming } }
        catch { stopPreview(); throw error }
    }

    func stopPreview() {
        previewTokens.clear()
        previewCamera?.stop()
        previewSession?.stop()
        previewCamera = nil
        previewSession = nil
    }

    func callback(_ url: URL) async throws {
        if let setupError { throw setupError }
        _ = try await Wearables.shared.handleUrl(url)
    }

    private func waitUntil(_ ready: () -> Bool) async throws {
        for _ in 0..<150 {
            if ready() { return }
            try await Task.sleep(for: .milliseconds(100))
        }
        throw Issue("Camera timed out. Check the glasses are on, worn and connected, then retry.")
    }

    func snapshot() async throws -> Data {
        if let setupError { throw setupError }
        stopPreview()
        let kit = Wearables.shared
        #if DEBUG
        guard kit.registrationState == .registered || mocked else { throw Issue("Connect your glasses first.") }
        #else
        guard kit.registrationState == .registered else { throw Issue("Connect your glasses first.") }
        #endif
        let selector = AutoDeviceSelector(wearables: kit)
        try await waitUntil { selector.activeDevice != nil }
        let session = try kit.createSession(deviceSelector: selector)
        try session.start()
        defer { session.stop() }
        try await waitUntil { session.state == .started }
        #if DEBUG
        if !mocked {
            if try await kit.checkPermissionStatus(.camera) != .granted {
                guard try await kit.requestPermission(.camera) == .granted else {
                    throw Issue("Allow camera access in Meta AI to scan.")
                }
            }
        }
        #else
        if try await kit.checkPermissionStatus(.camera) != .granted {
            guard try await kit.requestPermission(.camera) == .granted else {
                throw Issue("Allow camera access in Meta AI to scan.")
            }
        }
        #endif
        try await waitUntil { session.state == .started }
        guard let camera = try session.addCamera() else { throw Issue("Camera unavailable.") }
        defer { camera.stop() }
        let stream = camera.stream
        let id = UUID()
        captureID = id
        photo = nil
        let listener = stream.photoDataPublisher.listen { [weak self] value in
            Task { @MainActor in
                if self?.captureID == id { self?.photo = value.data }
            }
        }
        defer {
            captureID = UUID()
            photo = nil
            stream.stop()
            Task { await listener.cancel() }
        }
        stream.start()
        try await waitUntil { stream.state == .streaming }
        guard stream.capturePhoto(format: .jpeg) else { throw Issue("Capture failed. Try again.") }
        try await waitUntil { self.photo != nil }
        return photo!
    }
}
