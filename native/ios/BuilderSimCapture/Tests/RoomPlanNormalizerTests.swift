import XCTest
@testable import BuilderSimCapture

final class RoomPlanNormalizerTests: XCTestCase {
    func testMeterToFeetContractPrecision() {
        // 1 m = 3.28083989501... ft; documented contract precision is
        // 3 decimals with banker's rounding, never silent truncation.
        XCTAssertEqual(RoomPlanNormalizer.feetString(fromMeters: 1.0),
                       "3.281")
        XCTAssertEqual(RoomPlanNormalizer.feetString(fromMeters: 0.3048),
                       "1")
        XCTAssertEqual(RoomPlanNormalizer.feetString(fromMeters: 3.6576),
                       "12")
        XCTAssertEqual(RoomPlanNormalizer.feetString(fromMeters: 2.744),
                       "9.003")
    }

    func testDraftsHaveStableKeysAndDropZeroDimensions() {
        let surfaces = [
            ScannedSurface(kind: .wall, widthMeters: 3.6576,
                           heightMeters: 2.744, confidence: .high),
            ScannedSurface(kind: .wall, widthMeters: 2.0,
                           heightMeters: 0, confidence: .medium),
            ScannedSurface(kind: .door, widthMeters: 0.9144,
                           heightMeters: 2.032, confidence: .medium),
        ]
        let drafts = RoomPlanNormalizer.drafts(from: surfaces)
        let keys = drafts.map(\.key)
        XCTAssertEqual(keys, ["wall_1.length", "wall_1.height",
                              "wall_2.length",
                              "door_1.width", "door_1.height"])
        // zero height was dropped, never sent as zero
        XCTAssertFalse(drafts.contains { $0.valueFeet == "0" })
        XCTAssertTrue(drafts.allSatisfy { $0.method == "lidar_roomplan" })
        XCTAssertTrue(drafts.allSatisfy { $0.unit == "ft" })
    }

    func testAppleConfidenceMapsAndIsNeverUpgraded() {
        let drafts = RoomPlanNormalizer.drafts(from: [
            ScannedSurface(kind: .window, widthMeters: 1,
                           heightMeters: 1, confidence: .low)])
        XCTAssertTrue(drafts.allSatisfy { $0.confidence == "low" })
    }

    func testSubmissionExcludesDeselectedAndCarriesIdempotencyKey() {
        var drafts = RoomPlanNormalizer.drafts(from: [
            ScannedSurface(kind: .wall, widthMeters: 3.6576,
                           heightMeters: 2.744, confidence: .high)])
        drafts[1].included = false
        let id = UUID(uuidString: "00000000-0000-4000-8000-000000000001")!
        let submission = RoomPlanNormalizer.submission(
            from: drafts, captureID: id, deviceInfo: "test device")
        XCTAssertEqual(submission.measurements.count, 1)
        XCTAssertEqual(submission.client_ref,
                       "roomplan-00000000-0000-4000-8000-000000000001")
        XCTAssertEqual(submission.provider_id, "ios-roomplan")
        XCTAssertTrue(submission.validate().isEmpty)
    }
}
