import XCTest
@testable import BuilderSimCapture

final class ContractPayloadTests: XCTestCase {
    func testValidationMirrorsServerRules() {
        var submission = ContractSubmission(measurements: [])
        XCTAssertEqual(submission.validate(), ["no measurements"])

        submission.measurements = [ContractMeasurement(
            key: String(repeating: "k", count: 65), label: "x",
            value: "0", unit: "furlong", method: "lidar_roomplan",
            confidence: "high")]
        let problems = submission.validate().joined(separator: "; ")
        XCTAssertTrue(problems.contains("key longer than 64"))
        XCTAssertTrue(problems.contains("unit 'furlong' not in contract"))
        XCTAssertTrue(problems.contains("value out of range"))

        submission.measurements = [ContractMeasurement(
            key: "ok", label: "ok", value: "not-a-number", unit: "ft",
            method: "lidar_roomplan", confidence: "high")]
        XCTAssertTrue(submission.validate().joined()
            .contains("not a decimal string"))
    }

    func testEncodedJSONMatchesSharedFixtureExactly() throws {
        // The same fixture the SERVER'S Python suite posts against the
        // live endpoint: if either side drifts, one of the two suites
        // fails.
        let submission = ContractSubmission(
            client_ref: "roomplan-00000000-0000-4000-8000-000000000001",
            device_info:
                "CONTRACT FIXTURE: BuilderSim Capture iOS example output",
            measurements: [
                ContractMeasurement(key: "wall_1.length",
                                    label: "Wall 1 - length",
                                    value: "12.06", unit: "ft",
                                    method: "lidar_roomplan",
                                    confidence: "high"),
                ContractMeasurement(key: "wall_1.height",
                                    label: "Wall 1 - height",
                                    value: "9.003", unit: "ft",
                                    method: "lidar_roomplan",
                                    confidence: "high"),
                ContractMeasurement(key: "door_1.width",
                                    label: "Door 1 - width",
                                    value: "3.0", unit: "ft",
                                    method: "lidar_roomplan",
                                    confidence: "medium"),
                ContractMeasurement(key: "door_1.height",
                                    label: "Door 1 - height",
                                    value: "6.667", unit: "ft",
                                    method: "lidar_roomplan",
                                    confidence: "medium"),
            ])
        let encoded = try submission.encodedJSON()
        let bundle = Bundle(for: Self.self)
        let url = try XCTUnwrap(bundle.url(
            forResource: "normalized_upload_example", withExtension: "json"))
        let fixture = try Data(contentsOf: url)
        let lhs = try JSONSerialization.jsonObject(with: encoded)
            as? NSDictionary
        let rhs = try JSONSerialization.jsonObject(with: fixture)
            as? NSDictionary
        XCTAssertEqual(lhs, rhs)
    }
}
