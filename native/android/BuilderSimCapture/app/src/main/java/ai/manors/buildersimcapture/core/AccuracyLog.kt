// Physical-acceptance test data tooling (Phase H owner tests): records
// reference-vs-ARCore comparisons and exports CSV. Pure logic, fully
// JVM-testable. NOTHING here contains a real physical measurement
// until the OWNER records one on a real device; no acceptance
// threshold is hardcoded (OWNER DECISION REQUIRED; candidate policies
// live in the physical-acceptance runbook).
package ai.manors.buildersimcapture.core

import java.math.BigDecimal
import java.math.RoundingMode

data class AccuracyEntry(
    val deviceModel: String,
    val androidVersion: String,
    val arcoreVersion: String,      // "unknown" when unavailable
    val depthSupported: Boolean,
    val measurementId: String,      // e.g. span_1 / "kitchen wall A"
    val referenceMethod: String,    // tape / laser
    val referenceValueFeet: String, // decimal string, owner-entered
    val arcoreValueFeet: String,    // decimal string, from the capture
    val runNumber: Int,
    val timestampMillis: Long,
    val notes: String = "",
) {
    /** Absolute error in feet, or null when either value is unusable
     *  (never silently zero). */
    fun absoluteErrorFeet(): BigDecimal? {
        val reference = referenceValueFeet.toBigDecimalOrNull() ?: return null
        val measured = arcoreValueFeet.toBigDecimalOrNull() ?: return null
        return (measured - reference).abs()
            .setScale(3, RoundingMode.HALF_EVEN)
    }

    /** Percentage error, or null when reference is unusable or zero. */
    fun percentErrorOfReference(): BigDecimal? {
        val reference = referenceValueFeet.toBigDecimalOrNull() ?: return null
        if (reference.signum() <= 0) return null
        val absolute = absoluteErrorFeet() ?: return null
        return absolute.multiply(BigDecimal(100))
            .divide(reference, 1, RoundingMode.HALF_EVEN)
    }
}

object AccuracyLog {
    val CSV_HEADER = listOf(
        "device_model", "android_version", "arcore_version",
        "depth_supported", "measurement_id", "reference_method",
        "reference_value_ft", "arcore_value_ft", "absolute_error_ft",
        "percent_error", "run_number", "timestamp_millis", "notes",
    ).joinToString(",")

    private fun escape(field: String): String =
        if (field.any { it == ',' || it == '"' || it == '\n' })
            '"' + field.replace("\"", "\"\"") + '"'
        else field

    fun toCsv(entries: List<AccuracyEntry>): String {
        val rows = entries.map { entry ->
            listOf(
                entry.deviceModel, entry.androidVersion,
                entry.arcoreVersion, entry.depthSupported.toString(),
                entry.measurementId, entry.referenceMethod,
                entry.referenceValueFeet, entry.arcoreValueFeet,
                entry.absoluteErrorFeet()?.toPlainString() ?: "unusable",
                entry.percentErrorOfReference()?.toPlainString()
                    ?: "unusable",
                entry.runNumber.toString(),
                entry.timestampMillis.toString(),
                entry.notes,
            ).joinToString(",") { escape(it) }
        }
        return (listOf(CSV_HEADER) + rows).joinToString("\n")
    }
}

private fun String.toBigDecimalOrNull(): BigDecimal? =
    try { BigDecimal(this.trim()) } catch (_: NumberFormatException) { null }
