// Pure measurement math: no ARCore types, so every rule is JVM-testable.
//
// Trust rules mirrored from the server and the iOS client:
// - ARCore world coordinates are METERS; the DOCUMENTED contract
//   precision is feet to 3 decimals, HALF_EVEN (0.001 ft is about
//   0.3 mm, finer than any phone depth sensor, so nothing honest is
//   lost and the choice is explicit, never a silent float round)
// - a distance of zero or between non-finite points is IMPOSSIBLE and
//   refused, never sent as zero
// - ARCore producing a number never upgrades confidence and never
//   makes a value verified: the server lands everything unverified
package ai.manors.buildersimcapture.core

import java.math.BigDecimal
import java.math.MathContext
import java.math.RoundingMode
import java.util.UUID
import kotlin.math.sqrt

data class WorldPoint(val x: Float, val y: Float, val z: Float) {
    val isFinite: Boolean
        get() = x.isFinite() && y.isFinite() && z.isFinite()
}

data class MeasurementDraft(
    val key: String,
    val label: String,
    var valueFeet: String,
    val unit: String = "ft",
    val method: String = "arcore_depth",
    val confidence: String,     // from the hit source, never upgraded
    var included: Boolean = true,
    var corrected: Boolean = false,
    val capturedAtMillis: Long,
)

object Normalizer {
    private val FEET_PER_METER = BigDecimal("3.28083989501312336")

    /** Euclidean distance in meters between two ARCore world points. */
    fun distanceMeters(a: WorldPoint, b: WorldPoint): Double {
        require(a.isFinite && b.isFinite) { "non-finite world point" }
        val dx = (a.x - b.x).toDouble()
        val dy = (a.y - b.y).toDouble()
        val dz = (a.z - b.z).toDouble()
        return sqrt(dx * dx + dy * dy + dz * dz)
    }

    /** Meters to the contract's feet string: 3 decimals, HALF_EVEN,
     *  trailing zeros stripped the way the server stores decimals. */
    fun feetString(meters: Double): String {
        require(meters.isFinite() && meters > 0) {
            "impossible distance: $meters"
        }
        val feet = BigDecimal(meters, MathContext.DECIMAL64)
            .multiply(FEET_PER_METER)
            .setScale(3, RoundingMode.HALF_EVEN)
            .stripTrailingZeros()
        require(feet > BigDecimal.ZERO) { "distance rounds to zero" }
        return feet.toPlainString()
    }

    /** Draft for one point-to-point span. Confidence policy: depth-based
     *  hits are at most MEDIUM, plane/feature hits LOW; a phone camera
     *  measurement never claims HIGH (mirrors the contract's honesty
     *  guidance). */
    fun span(index: Int, a: WorldPoint, b: WorldPoint,
             depthBased: Boolean, capturedAtMillis: Long): MeasurementDraft =
        MeasurementDraft(
            key = "span_$index",
            label = "Span $index (point to point)",
            valueFeet = feetString(distanceMeters(a, b)),
            confidence = if (depthBased) "medium" else "low",
            capturedAtMillis = capturedAtMillis)

    fun submission(drafts: List<MeasurementDraft>, captureId: UUID,
                   deviceInfo: String): ContractSubmission =
        ContractSubmission(
            clientRef = "arcore-${captureId.toString().lowercase()}",
            deviceInfo = deviceInfo.take(255),
            measurements = drafts.filter { it.included }.map {
                ContractMeasurement(
                    key = it.key, label = it.label, value = it.valueFeet,
                    unit = it.unit, method = it.method,
                    confidence = it.confidence)
            })
}
