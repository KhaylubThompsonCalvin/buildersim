// Pure JVM tests: synthetic coordinates ONLY, never called real
// physical measurements. NOT YET EXECUTED in the authoring environment
// (no Android/JVM toolchain there); run with the Gradle test task in
// Android Studio.
package ai.manors.buildersimcapture.core

import org.junit.Assert.*
import org.junit.Test
import java.util.UUID

class NormalizerTest {
    @Test fun euclideanDistanceFromWorldCoordinates() {
        val a = WorldPoint(0f, 0f, 0f)
        val b = WorldPoint(3f, 4f, 0f)
        assertEquals(5.0, Normalizer.distanceMeters(a, b), 1e-9)
        val c = WorldPoint(1f, 2f, 2f)
        assertEquals(3.0, Normalizer.distanceMeters(
            WorldPoint(0f, 0f, 0f), c), 1e-9)
    }

    @Test fun metersToFeetContractPrecision() {
        assertEquals("3.281", Normalizer.feetString(1.0))
        assertEquals("1", Normalizer.feetString(0.3048))
        assertEquals("12", Normalizer.feetString(3.6576))
        assertEquals("12.382", Normalizer.feetString(3.774))
    }

    @Test fun impossibleValuesRefusedNeverZero() {
        assertThrows(IllegalArgumentException::class.java) {
            Normalizer.feetString(0.0)
        }
        assertThrows(IllegalArgumentException::class.java) {
            Normalizer.feetString(-1.0)
        }
        assertThrows(IllegalArgumentException::class.java) {
            Normalizer.feetString(Double.NaN)
        }
        assertThrows(IllegalArgumentException::class.java) {
            Normalizer.distanceMeters(
                WorldPoint(Float.NaN, 0f, 0f), WorldPoint(0f, 0f, 0f))
        }
    }

    @Test fun spanKeysStableAndConfidenceNeverHigh() {
        val a = WorldPoint(0f, 0f, 0f)
        val b = WorldPoint(1f, 0f, 0f)
        val depth = Normalizer.span(1, a, b, depthBased = true,
                                    capturedAtMillis = 1L)
        val plane = Normalizer.span(2, a, b, depthBased = false,
                                    capturedAtMillis = 2L)
        assertEquals("span_1", depth.key)
        assertEquals("span_2", plane.key)
        assertEquals("medium", depth.confidence)  // depth: at most medium
        assertEquals("low", plane.confidence)
        assertNotEquals("high", depth.confidence)
    }

    @Test fun submissionExcludesDeselectedAndCarriesIdempotencyKey() {
        val drafts = listOf(
            Normalizer.span(1, WorldPoint(0f, 0f, 0f),
                            WorldPoint(1f, 0f, 0f), true, 1L),
            Normalizer.span(2, WorldPoint(0f, 0f, 0f),
                            WorldPoint(2f, 0f, 0f), true, 2L)
                .copy(included = false))
        val id = UUID.fromString("00000000-0000-4000-8000-000000000002")
        val submission = Normalizer.submission(drafts, id, "test device")
        assertEquals(1, submission.measurements.size)
        assertEquals("arcore-00000000-0000-4000-8000-000000000002",
                     submission.clientRef)
        assertTrue(submission.validate().isEmpty())
        assertEquals("android-arcore", ContractSubmission.PROVIDER_ID)
    }
}

class ContractTest {
    @Test fun validationMirrorsServerRules() {
        val bad = ContractSubmission(
            clientRef = null, deviceInfo = null,
            measurements = listOf(ContractMeasurement(
                key = "k".repeat(65), label = "x", value = "0",
                unit = "furlong", method = "arcore_depth",
                confidence = "medium")))
        val problems = bad.validate().joinToString("; ")
        assertTrue(problems.contains("key longer than 64"))
        assertTrue(problems.contains("unit 'furlong' not in contract"))
        assertTrue(problems.contains("value out of range"))
        assertTrue(ContractSubmission(null, null, emptyList())
            .validate().contains("no measurements"))
    }

    @Test fun jsonMatchesSharedFixtureShape() {
        val submission = ContractSubmission(
            clientRef = "arcore-00000000-0000-4000-8000-000000000002",
            deviceInfo =
                "CONTRACT FIXTURE: BuilderSim Capture Android example output",
            measurements = listOf(
                ContractMeasurement("span_1", "Span 1 (point to point)",
                    "12.382", "ft", "arcore_depth", "medium"),
                ContractMeasurement("span_2", "Span 2 (point to point)",
                    "8.005", "ft", "arcore_depth", "medium"),
                ContractMeasurement("span_3", "Span 3 (point to point)",
                    "2.667", "ft", "arcore_depth", "low")))
        val json = submission.toJson()
        assertEquals("android-arcore", json.getString("provider_id"))
        assertEquals(3, json.getJSONArray("measurements").length())
        val first = json.getJSONArray("measurements").getJSONObject(0)
        assertEquals("12.382", first.getString("value"))
        assertEquals("arcore_depth", first.getString("method"))
        // the Python suite posts the same fixture against the live
        // endpoint (tests/test_native_arcore.py)
    }
}

class AccuracyLogTest {
    @Test fun errorsComputedOrHonestlyUnusable() {
        val entry = AccuracyEntry(
            deviceModel = "SyntheticPhone", androidVersion = "14",
            arcoreVersion = "unknown", depthSupported = true,
            measurementId = "span_1", referenceMethod = "tape",
            referenceValueFeet = "12.000", arcoreValueFeet = "12.382",
            runNumber = 1, timestampMillis = 0L)
        assertEquals("0.382", entry.absoluteErrorFeet()!!.toPlainString())
        assertEquals("3.2",
            entry.percentErrorOfReference()!!.toPlainString())
        val broken = entry.copy(referenceValueFeet = "not-a-number")
        assertNull(broken.absoluteErrorFeet())
        val csv = AccuracyLog.toCsv(listOf(entry, broken))
        assertTrue(csv.startsWith(AccuracyLog.CSV_HEADER))
        assertTrue(csv.contains("unusable"))
    }
}
