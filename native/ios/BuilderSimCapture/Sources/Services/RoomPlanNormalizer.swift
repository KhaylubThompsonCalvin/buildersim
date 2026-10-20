// RoomPlan output -> BuilderSim measurement drafts.
//
// Trust rules, mirrored from the server:
// - source precision is never silently discarded: RoomPlan reports
//   Float32 meters; the DOCUMENTED contract precision here is feet to
//   3 decimal places (0.001 ft is about 0.3 mm, far finer than LiDAR
//   itself, so nothing honest is lost, and the choice is explicit)
// - Apple's per-surface confidence maps 1:1 (high/medium/low) and
//   stays DISTINCT from BuilderSim verification: the server lands
//   every device measurement unverified regardless
// - the capture timestamp and method (lidar_roomplan) always travel
//   with the value
import Foundation

/// Provider-neutral view of a scanned surface so normalization is a
/// pure function testable on any platform. The RoomPlan adapter (in
/// CaptureView.swift, compiled only where RoomPlan exists) maps
/// CapturedRoom.Surface into this.
struct ScannedSurface: Equatable {
    enum Kind: String { case wall, door, window, opening }
    enum SourceConfidence: String { case high, medium, low }

    var kind: Kind
    var widthMeters: Float
    var heightMeters: Float
    var confidence: SourceConfidence
}

struct MeasurementDraft: Identifiable, Equatable {
    var id = UUID()
    var key: String
    var label: String
    var valueFeet: String      // decimal string, 3 dp, contract-ready
    var unit: String = "ft"
    var method: String = "lidar_roomplan"
    var confidence: String     // from Apple, never upgraded
    var included: Bool = true  // review gate: user may exclude
    var corrected: Bool = false
    var capturedAt: Date
}

enum RoomPlanNormalizer {
    static let feetPerMeter = Decimal(string: "3.28083989501312336")!

    /// Meters (Float32 from RoomPlan) to a feet decimal string at the
    /// documented 3-decimal contract precision, banker's rounding.
    static func feetString(fromMeters meters: Float) -> String {
        let asDecimal = Decimal(string: String(format: "%.6f", meters))
            ?? Decimal(0)
        var product = asDecimal * feetPerMeter
        var rounded = Decimal()
        NSDecimalRound(&rounded, &product, 3, .bankers)
        return NSDecimalNumber(decimal: rounded).stringValue
    }

    /// Deterministic drafts with stable keys (wall_1.length,
    /// wall_1.height, door_1.width, ...). Zero-sized dimensions are
    /// dropped, never sent as zeros.
    static func drafts(from surfaces: [ScannedSurface],
                       capturedAt: Date = Date()) -> [MeasurementDraft] {
        var counters: [ScannedSurface.Kind: Int] = [:]
        var drafts: [MeasurementDraft] = []
        for surface in surfaces {
            let ordinal = (counters[surface.kind] ?? 0) + 1
            counters[surface.kind] = ordinal
            let base = "\(surface.kind.rawValue)_\(ordinal)"
            let title = "\(surface.kind.rawValue.capitalized) \(ordinal)"
            let horizontal = surface.kind == .wall ? "length" : "width"
            let horizontalName = surface.kind == .wall ? "length" : "width"
            let pairs: [(String, String, Float)] = [
                ("\(base).\(horizontal)", "\(title) - \(horizontalName)",
                 surface.widthMeters),
                ("\(base).height", "\(title) - height",
                 surface.heightMeters),
            ]
            for (key, label, meters) in pairs where meters > 0 {
                drafts.append(MeasurementDraft(
                    key: key, label: label,
                    valueFeet: feetString(fromMeters: meters),
                    confidence: surface.confidence.rawValue,
                    capturedAt: capturedAt))
            }
        }
        return drafts
    }

    /// The contract submission from the REVIEWED drafts (only included
    /// ones). client_ref is the capture's own UUID: idempotency.
    static func submission(from drafts: [MeasurementDraft],
                           captureID: UUID,
                           deviceInfo: String) -> ContractSubmission {
        ContractSubmission(
            client_ref: "roomplan-\(captureID.uuidString.lowercased())",
            device_info: String(deviceInfo.prefix(255)),
            measurements: drafts.filter(\.included).map { draft in
                ContractMeasurement(
                    key: draft.key, label: draft.label,
                    value: draft.valueFeet, unit: draft.unit,
                    method: draft.method, confidence: draft.confidence)
            })
    }
}
