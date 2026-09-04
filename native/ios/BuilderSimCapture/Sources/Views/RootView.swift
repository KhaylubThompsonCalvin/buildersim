import SwiftUI
#if canImport(RoomPlan)
import RoomPlan
#endif

struct RootView: View {
    static var roomPlanSupported: Bool {
        #if canImport(RoomPlan)
        if #available(iOS 17.0, *) { return RoomCaptureSession.isSupported }
        return false
        #else
        return false
        #endif
    }

    @State private var configured = CredentialStore.client() != nil

    var body: some View {
        NavigationStack {
            List {
                Section("BuilderSim Capture") {
                    if Self.roomPlanSupported {
                        NavigationLink("Scan a room") { JobSelectView() }
                    } else {
                        VStack(alignment: .leading, spacing: 6) {
                            Text("Room scanning is not supported on this device.")
                                .font(.headline)
                            Text("RoomPlan needs an iPhone Pro or iPad Pro "
                                 + "with a LiDAR scanner. You can still "
                                 + "enter measurements by hand in "
                                 + "BuilderSim itself.")
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
                Section("Setup") {
                    NavigationLink("Settings") { SettingsView() }
                    if !configured {
                        Text("Server address and device credential are "
                             + "not configured yet.")
                            .font(.footnote).foregroundStyle(.orange)
                    }
                }
                Section {
                    Text("Every scanned value lands UNVERIFIED in "
                         + "BuilderSim until the contractor confirms or "
                         + "corrects it. This app is evidence capture, "
                         + "not the decision.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Capture")
            .onAppear { configured = CredentialStore.client() != nil }
        }
    }
}
