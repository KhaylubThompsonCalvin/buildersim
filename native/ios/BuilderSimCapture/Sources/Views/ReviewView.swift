import SwiftUI

// The human gate BEFORE upload: every value visible, editable, and
// excludable. Source is labeled RoomPlan / LiDAR on every row, and the
// screen says plainly that the server will hold everything unverified.
struct ReviewView: View {
    let jobSlug: String
    let jobName: String
    @State var drafts: [MeasurementDraft]
    let captureID: UUID
    @State private var uploading = false
    @State private var outcome: UploadOutcome?
    @State private var errorText: String?

    var body: some View {
        List {
            Section {
                Text("Source: RoomPlan / LiDAR. Values are in feet "
                     + "(3 decimals). Everything you send lands "
                     + "UNVERIFIED in BuilderSim until it is confirmed "
                     + "or corrected there.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            Section("Measurements (\(drafts.filter(\.included).count) selected)") {
                ForEach($drafts) { $draft in
                    HStack {
                        Toggle(isOn: $draft.included) {
                            VStack(alignment: .leading) {
                                Text(draft.label)
                                HStack(spacing: 6) {
                                    TextField("value", text: Binding(
                                        get: { draft.valueFeet },
                                        set: { newValue in
                                            if newValue != draft.valueFeet {
                                                draft.valueFeet = newValue
                                                draft.corrected = true
                                            }
                                        }))
                                        .keyboardType(.decimalPad)
                                        .frame(maxWidth: 90)
                                    Text("ft")
                                    Text("RoomPlan · \(draft.confidence)"
                                         + (draft.corrected ? " · edited" : ""))
                                        .font(.footnote)
                                        .foregroundStyle(.secondary)
                                }
                            }
                        }
                    }
                }
            }
            Section {
                Button(uploading ? "Uploading..." : "Send to BuilderSim") {
                    Task { await upload() }
                }
                .disabled(uploading || drafts.filter(\.included).isEmpty)
                if let outcome {
                    Text(outcome.idempotentReplay
                         ? "Already uploaded earlier (idempotent): session "
                           + outcome.session
                         : "Uploaded: \(outcome.accepted) measurement(s), "
                           + "session \(outcome.session). Confirm them on "
                           + "the BuilderSim measure page.")
                        .foregroundStyle(.green)
                }
                if let errorText {
                    Text(errorText).foregroundStyle(.red)
                }
            }
        }
        .navigationTitle("Review · \(jobName)")
    }

    @MainActor
    private func upload() async {
        guard let client = CredentialStore.client() else {
            errorText = APIError.notConfigured.errorDescription
            return
        }
        uploading = true
        defer { uploading = false }
        errorText = nil
        let submission = RoomPlanNormalizer.submission(
            from: drafts, captureID: captureID,
            deviceInfo: DeviceInfo.current)
        do {
            outcome = try await client.upload(submission, jobSlug: jobSlug)
        } catch let error as APIError {
            errorText = error.errorDescription
        } catch {
            errorText = APIError.transport(error.localizedDescription)
                .errorDescription
        }
    }
}

enum DeviceInfo {
    static var current: String {
        #if canImport(UIKit)
        let device = UIDevice.current
        return "\(device.model), \(device.systemName) "
            + "\(device.systemVersion), BuilderSim Capture iOS"
        #else
        return "BuilderSim Capture iOS"
        #endif
    }
}

#if canImport(UIKit)
import UIKit
#endif
