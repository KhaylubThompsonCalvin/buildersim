import SwiftUI

struct SettingsView: View {
    @State private var baseURL = CredentialStore.load(key: "base_url") ?? ""
    @State private var credential =
        CredentialStore.load(key: "device_credential") ?? ""
    @State private var saved = false

    var body: some View {
        Form {
            Section("Server") {
                TextField("https://your-buildersim-server", text: $baseURL)
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            }
            Section("Device credential") {
                SecureField("bsd_...", text: $credential)
                Text("Issued once at /admin/devices. Stored only in this "
                     + "device's Keychain. It can ingest measurements and "
                     + "nothing else; it is never a login.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            Button("Save") {
                CredentialStore.save(
                    baseURL.trimmingCharacters(in: .whitespaces),
                    key: "base_url")
                CredentialStore.save(
                    credential.trimmingCharacters(in: .whitespaces),
                    key: "device_credential")
                saved = true
            }
            if saved { Text("Saved.").foregroundStyle(.green) }
        }
        .navigationTitle("Settings")
    }
}
