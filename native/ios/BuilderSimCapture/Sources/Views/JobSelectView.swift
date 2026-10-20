import SwiftUI

// Job selection uses the server's device-scoped list; the user picks
// from jobs the credential's company actually has. No free-typed
// foreign identifiers.
struct JobSelectView: View {
    @State private var jobs: [ContractJob] = []
    @State private var errorText: String?
    @State private var loading = false

    var body: some View {
        List {
            if loading { ProgressView() }
            if let errorText {
                Text(errorText).foregroundStyle(.red)
            }
            ForEach(jobs) { job in
                NavigationLink {
                    CaptureView(jobSlug: job.slug, jobName: job.name)
                } label: {
                    VStack(alignment: .leading) {
                        Text(job.name).font(.headline)
                        Text("\(job.slug) · \(job.status)")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                }
            }
        }
        .navigationTitle("Choose a job")
        .task { await load() }
        .refreshable { await load() }
    }

    @MainActor
    private func load() async {
        guard let client = CredentialStore.client() else {
            errorText = APIError.notConfigured.errorDescription
            return
        }
        loading = true
        defer { loading = false }
        do {
            jobs = try await client.jobs()
            errorText = jobs.isEmpty
                ? "No jobs on the server yet. Create one in BuilderSim first."
                : nil
        } catch let error as APIError {
            errorText = error.errorDescription
        } catch {
            errorText = APIError.transport(error.localizedDescription)
                .errorDescription
        }
    }
}
