// Wire contract device-capture/v1, mirroring
// docs/api/device-capture-contract-v1.md exactly. The server rejects
// unknown fields; these classes are the whole vocabulary. Serialization
// is hand-rolled (org.json) to keep dependencies minimal and the byte
// shape explicit.
package ai.manors.buildersimcapture.core

import org.json.JSONArray
import org.json.JSONObject
import java.math.BigDecimal

data class ContractMeasurement(
    val key: String?,          // stable identity, max 64
    val label: String,         // required, max 255
    val value: String,         // DECIMAL AS STRING, 0 < v < 100000
    val unit: String,          // ft, in, sf, lf, m, cm
    val method: String,        // arcore_depth for this client
    val confidence: String,    // high / medium / low
)

data class ContractSubmission(
    val clientRef: String?,    // idempotency key: capture UUID
    val deviceInfo: String?,   // max 255
    val measurements: List<ContractMeasurement>,
) {
    companion object {
        const val PROVIDER_ID = "android-arcore"
        const val MAX_MEASUREMENTS = 50
        val UNITS = setOf("ft", "in", "sf", "lf", "m", "cm")
    }

    /** Client-side mirror of server validation: fail HERE with named
     *  reasons instead of a round trip. Server stays the authority. */
    fun validate(): List<String> {
        val problems = mutableListOf<String>()
        if (measurements.isEmpty()) problems.add("no measurements")
        if (measurements.size > MAX_MEASUREMENTS)
            problems.add("more than $MAX_MEASUREMENTS measurements")
        if ((clientRef?.length ?: 0) > 128)
            problems.add("client_ref longer than 128")
        if ((deviceInfo?.length ?: 0) > 255)
            problems.add("device_info longer than 255")
        measurements.forEachIndexed { index, item ->
            if (item.label.isEmpty() || item.label.length > 255)
                problems.add("item $index: bad label")
            if ((item.key?.length ?: 0) > 64)
                problems.add("item $index: key longer than 64")
            if (item.unit !in UNITS)
                problems.add("item $index: unit '${item.unit}' not in contract")
            val value = item.value.toBigDecimalOrNull()
            when {
                value == null ->
                    problems.add("item $index: value is not a decimal string")
                value <= BigDecimal.ZERO || value >= BigDecimal(100000) ->
                    problems.add("item $index: value out of range")
            }
        }
        return problems
    }

    fun toJson(): JSONObject = JSONObject().apply {
        put("provider_id", PROVIDER_ID)
        clientRef?.let { put("client_ref", it) }
        deviceInfo?.let { put("device_info", it) }
        put("measurements", JSONArray(measurements.map { m ->
            JSONObject().apply {
                m.key?.let { put("key", it) }
                put("label", m.label)
                put("value", m.value)
                put("unit", m.unit)
                put("method", m.method)
                put("confidence", m.confidence)
            }
        }))
    }
}

private fun String.toBigDecimalOrNull(): BigDecimal? =
    try { BigDecimal(this) } catch (_: NumberFormatException) { null }

data class ContractJob(val slug: String, val name: String, val status: String)

data class UploadOutcome(
    val session: String,
    val accepted: Int,
    val idempotentReplay: Boolean,
)
