// BuilderSim device API client: bearer auth, honest failures.
// Offline or transport failure NEVER reports success; the server's
// idempotency (client_ref) makes retrying the same capture safe.
import Foundation

enum APIError: LocalizedError, Equatable {
    case notConfigured
    case invalidCredential          // 401
    case wrongScope                 // 403
    case unknownJob                 // 404
    case rateLimited                // 429
    case validation(String)         // 400, server-named reason
    case transport(String)          // no response at all
    case unexpected(Int)

    var errorDescription: String? {
        switch self {
        case .notConfigured:
            return "Enter the server address and device credential in Settings."
        case .invalidCredential:
            return "The device credential was rejected. Ask the admin for a new one."
        case .wrongScope:
            return "This credential lacks the required scope."
        case .unknownJob:
            return "That job does not exist on the server."
        case .rateLimited:
            return "Rate limit reached; wait a moment and retry."
        case .validation(let message):
            return "The server refused the submission: \(message)"
        case .transport(let message):
            return "Could not reach the server (\(message)). Nothing was uploaded."
        case .unexpected(let code):
            return "Unexpected server response (\(code))."
        }
    }
}

struct UploadOutcome: Equatable {
    var session: String
    var accepted: Int
    var idempotentReplay: Bool
}

protocol HTTPTransport {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse)
}

struct URLSessionTransport: HTTPTransport {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw APIError.transport("non-HTTP response")
        }
        return (data, http)
    }
}

struct APIClient {
    var baseURL: URL
    var credential: String          // bsd_<id>.<secret>
    var transport: HTTPTransport = URLSessionTransport()

    private func request(_ path: String, method: String = "GET",
                         body: Data? = nil) -> URLRequest {
        var request = URLRequest(url: baseURL.appendingPathComponent(path))
        request.httpMethod = method
        request.setValue("Bearer \(credential)",
                         forHTTPHeaderField: "Authorization")
        if let body {
            request.httpBody = body
            request.setValue("application/json",
                             forHTTPHeaderField: "Content-Type")
        }
        return request
    }

    private func failure(_ status: Int, _ data: Data) -> APIError {
        switch status {
        case 401: return .invalidCredential
        case 403: return .wrongScope
        case 404: return .unknownJob
        case 429: return .rateLimited
        case 400:
            let named = (try? JSONDecoder().decode(
                ContractErrorResponse.self, from: data))?.error
            return .validation(named ?? "validation failed")
        default: return .unexpected(status)
        }
    }

    func jobs() async throws -> [ContractJob] {
        let (data, http): (Data, HTTPURLResponse)
        do {
            (data, http) = try await transport.send(
                request("api/device/v1/jobs"))
        } catch let error as APIError { throw error } catch {
            throw APIError.transport(error.localizedDescription)
        }
        guard http.statusCode == 200 else { throw failure(http.statusCode, data) }
        return try JSONDecoder()
            .decode(ContractJobsResponse.self, from: data).jobs
    }

    func upload(_ submission: ContractSubmission,
                jobSlug: String) async throws -> UploadOutcome {
        let problems = submission.validate()
        guard problems.isEmpty else {
            throw APIError.validation(problems.joined(separator: "; "))
        }
        let body = try submission.encodedJSON()
        let (data, http): (Data, HTTPURLResponse)
        do {
            (data, http) = try await transport.send(request(
                "api/device/v1/jobs/\(jobSlug)/measurements",
                method: "POST", body: body))
        } catch let error as APIError { throw error } catch {
            throw APIError.transport(error.localizedDescription)
        }
        guard http.statusCode == 201 || http.statusCode == 200 else {
            throw failure(http.statusCode, data)
        }
        let ok = try JSONDecoder()
            .decode(ContractSuccessResponse.self, from: data)
        return UploadOutcome(session: ok.session, accepted: ok.accepted,
                             idempotentReplay: ok.idempotent_replay)
    }
}
