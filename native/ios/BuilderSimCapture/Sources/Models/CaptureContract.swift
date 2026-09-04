// Wire contract device-capture/v1. Mirrors
// docs/api/device-capture-contract-v1.md EXACTLY; the server rejects
// unknown fields, so these structs are the whole vocabulary.
import Foundation

enum ContractUnit: String, Codable, CaseIterable {
    case ft, inches = "in", sf, lf, m, cm
}

enum ContractMethod: String, Codable {
    case manual, laser
    case lidarRoomplan = "lidar_roomplan"
    case arcoreDepth = "arcore_depth"
    case rgbMetricDepth = "rgb_metric_depth"
    case importedPlan = "imported_plan"
}

enum ContractConfidence: String, Codable {
    case high, medium, low
}

struct ContractMeasurement: Codable, Equatable {
    var key: String?          // stable identity, max 64
    var label: String         // required, max 255
    var value: String         // DECIMAL AS STRING, 0 < v < 100000
    var unit: String          // ContractUnit raw value
    var method: String        // ContractMethod raw value
    var confidence: String    // ContractConfidence raw value
}

struct ContractSubmission: Codable, Equatable {
    static let providerID = "ios-roomplan"
    static let contractVersion = "device-capture/v1"
    static let maxMeasurements = 50

    var provider_id: String = ContractSubmission.providerID
    var client_ref: String?   // idempotency key: the capture's own UUID
    var device_info: String?  // max 255
    var measurements: [ContractMeasurement]

    /// Client-side mirror of the server's validation rules so an
    /// invalid submission fails HERE with a named reason instead of a
    /// round trip. The server remains the authority.
    func validate() -> [String] {
        var problems: [String] = []
        if measurements.isEmpty { problems.append("no measurements") }
        if measurements.count > Self.maxMeasurements {
            problems.append("more than \(Self.maxMeasurements) measurements")
        }
        if let ref = client_ref, ref.count > 128 {
            problems.append("client_ref longer than 128")
        }
        if let info = device_info, info.count > 255 {
            problems.append("device_info longer than 255")
        }
        for (index, item) in measurements.enumerated() {
            if item.label.isEmpty || item.label.count > 255 {
                problems.append("item \(index): bad label")
            }
            if let key = item.key, key.count > 64 {
                problems.append("item \(index): key longer than 64")
            }
            if ContractUnit(rawValue: item.unit) == nil {
                problems.append("item \(index): unit '\(item.unit)' not in contract")
            }
            if let value = Decimal(string: item.value) {
                if value <= 0 || value >= 100000 {
                    problems.append("item \(index): value out of range")
                }
            } else {
                problems.append("item \(index): value is not a decimal string")
            }
        }
        return problems
    }

    func encodedJSON() throws -> Data {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        return try encoder.encode(self)
    }
}

struct ContractSuccessResponse: Codable {
    var contract: String
    var session: String
    var status: String
    var accepted: Int
    var idempotent_replay: Bool
    var credential: String
    var note: String
}

struct ContractErrorResponse: Codable {
    var error: String
}

struct ContractJob: Codable, Identifiable, Equatable {
    var slug: String
    var name: String
    var status: String
    var id: String { slug }
}

struct ContractJobsResponse: Codable {
    var contract: String
    var jobs: [ContractJob]
}
