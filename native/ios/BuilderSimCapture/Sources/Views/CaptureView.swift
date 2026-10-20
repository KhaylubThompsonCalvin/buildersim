import SwiftUI
#if canImport(RoomPlan)
import RoomPlan

// RoomCaptureView wrapper: Apple runs the guidance UX; when the user
// stops, the PROCESSED CapturedRoom is adapted into provider-neutral
// ScannedSurface values for the pure normalizer.
@available(iOS 17.0, *)
final class CaptureCoordinator: NSObject, ObservableObject,
    RoomCaptureViewDelegate, RoomCaptureSessionDelegate {
    @Published var surfaces: [ScannedSurface]?
    @Published var failure: String?
    let captureID = UUID()
    let capturedAt = Date()

    func captureView(shouldPresent roomDataForProcessing: CapturedRoomData,
                     error: Error?) -> Bool { true }

    func captureView(didPresent processedResult: CapturedRoom,
                     error: Error?) {
        if let error {
            failure = "Capture failed: \(error.localizedDescription)"
            return
        }
        surfaces = CapturedRoomAdapter.surfaces(from: processedResult)
    }
}

@available(iOS 17.0, *)
enum CapturedRoomAdapter {
    static func confidence(_ value: CapturedRoom.Confidence)
        -> ScannedSurface.SourceConfidence {
        switch value {
        case .high: return .high
        case .medium: return .medium
        default: return .low
        }
    }

    /// Structured walls, doors, windows, and openings; dimensions are
    /// meters (x = width/length, y = height) straight from RoomPlan.
    static func surfaces(from room: CapturedRoom) -> [ScannedSurface] {
        func map(_ items: [CapturedRoom.Surface],
                 _ kind: ScannedSurface.Kind) -> [ScannedSurface] {
            items.map {
                ScannedSurface(kind: kind,
                               widthMeters: $0.dimensions.x,
                               heightMeters: $0.dimensions.y,
                               confidence: confidence($0.confidence))
            }
        }
        return map(room.walls, .wall) + map(room.doors, .door)
            + map(room.windows, .window) + map(room.openings, .opening)
    }
}

@available(iOS 17.0, *)
struct RoomCaptureRepresentable: UIViewRepresentable {
    @ObservedObject var coordinator: CaptureCoordinator

    func makeUIView(context: Context) -> RoomCaptureView {
        let view = RoomCaptureView(frame: .zero)
        view.delegate = coordinator
        view.captureSession.run(
            configuration: RoomCaptureSession.Configuration())
        return view
    }

    func updateUIView(_ uiView: RoomCaptureView, context: Context) {}

    static func dismantleUIView(_ uiView: RoomCaptureView,
                                coordinator: ()) {
        uiView.captureSession.stop()
    }
}
#endif

struct CaptureView: View {
    let jobSlug: String
    let jobName: String

    var body: some View {
        #if canImport(RoomPlan)
        if #available(iOS 17.0, *) {
            CaptureFlow(jobSlug: jobSlug, jobName: jobName)
        } else { unsupported }
        #else
        unsupported
        #endif
    }

    private var unsupported: some View {
        Text("Room scanning is not supported on this device.")
            .navigationTitle(jobName)
    }
}

#if canImport(RoomPlan)
@available(iOS 17.0, *)
private struct CaptureFlow: View {
    let jobSlug: String
    let jobName: String
    @StateObject private var coordinator = CaptureCoordinator()
    @State private var finished = false

    var body: some View {
        ZStack(alignment: .bottom) {
            RoomCaptureRepresentable(coordinator: coordinator)
                .ignoresSafeArea()
            if let failure = coordinator.failure {
                Text(failure).padding().background(.thinMaterial)
            }
            Button("Done scanning") { finished = true }
                .buttonStyle(.borderedProminent)
                .padding(.bottom, 24)
        }
        .navigationTitle(jobName)
        .navigationDestination(isPresented: Binding(
            get: { finished && coordinator.surfaces != nil },
            set: { _ in })) {
            ReviewView(
                jobSlug: jobSlug, jobName: jobName,
                drafts: RoomPlanNormalizer.drafts(
                    from: coordinator.surfaces ?? [],
                    capturedAt: coordinator.capturedAt),
                captureID: coordinator.captureID)
        }
    }
}
#endif
