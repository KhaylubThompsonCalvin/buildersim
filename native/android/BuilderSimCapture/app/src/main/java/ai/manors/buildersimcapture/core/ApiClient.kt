// BuilderSim device API client: bearer auth, honest failures. Offline
// or transport failure never reports success; server-side idempotency
// (client_ref) makes retrying the same capture safe.
package ai.manors.buildersimcapture.core

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

sealed class ApiResult<out T> {
    data class Ok<T>(val value: T) : ApiResult<T>()
    data class Failed(val message: String) : ApiResult<Nothing>()
}

class ApiClient(private val baseUrl: String, private val credential: String) {

    private fun failureFor(status: Int, body: String): String = when (status) {
        401 -> "The device credential was rejected. Ask the admin for a new one."
        403 -> "This credential lacks the required scope."
        404 -> "That job does not exist on the server."
        429 -> "Rate limit reached; wait a moment and retry."
        400 -> {
            val named = runCatching {
                JSONObject(body).optString("error")
            }.getOrNull()
            "The server refused the submission: " +
                (named?.takeIf { it.isNotEmpty() } ?: "validation failed")
        }
        else -> "Unexpected server response ($status)."
    }

    private suspend fun request(path: String, method: String,
                                body: String? = null):
        ApiResult<Pair<Int, String>> = withContext(Dispatchers.IO) {
        try {
            val connection = URL(baseUrl.trimEnd('/') + path)
                .openConnection() as HttpURLConnection
            connection.requestMethod = method
            connection.connectTimeout = 15000
            connection.readTimeout = 30000
            connection.setRequestProperty(
                "Authorization", "Bearer $credential")
            if (body != null) {
                connection.doOutput = true
                connection.setRequestProperty(
                    "Content-Type", "application/json")
                connection.outputStream.use {
                    it.write(body.toByteArray(Charsets.UTF_8))
                }
            }
            val status = connection.responseCode
            val stream = if (status < 400) connection.inputStream
                         else connection.errorStream
            val text = stream?.bufferedReader()?.use { it.readText() } ?: ""
            ApiResult.Ok(status to text)
        } catch (exception: Exception) {
            ApiResult.Failed(
                "Could not reach the server " +
                "(${exception.javaClass.simpleName}). Nothing was uploaded.")
        }
    }

    suspend fun jobs(): ApiResult<List<ContractJob>> =
        when (val result = request("/api/device/v1/jobs", "GET")) {
            is ApiResult.Failed -> result
            is ApiResult.Ok -> {
                val (status, text) = result.value
                if (status != 200) ApiResult.Failed(failureFor(status, text))
                else runCatching {
                    val array = JSONObject(text).getJSONArray("jobs")
                    ApiResult.Ok((0 until array.length()).map { i ->
                        val item = array.getJSONObject(i)
                        ContractJob(item.getString("slug"),
                                    item.getString("name"),
                                    item.getString("status"))
                    })
                }.getOrElse {
                    ApiResult.Failed("Unreadable server response.")
                }
            }
        }

    suspend fun upload(submission: ContractSubmission,
                       jobSlug: String): ApiResult<UploadOutcome> {
        val problems = submission.validate()
        if (problems.isNotEmpty()) {
            return ApiResult.Failed(
                "Refusing to upload: " + problems.joinToString("; "))
        }
        val result = request(
            "/api/device/v1/jobs/$jobSlug/measurements", "POST",
            submission.toJson().toString())
        return when (result) {
            is ApiResult.Failed -> result
            is ApiResult.Ok -> {
                val (status, text) = result.value
                if (status != 200 && status != 201) {
                    ApiResult.Failed(failureFor(status, text))
                } else runCatching {
                    val body = JSONObject(text)
                    ApiResult.Ok(UploadOutcome(
                        session = body.getString("session"),
                        accepted = body.getInt("accepted"),
                        idempotentReplay =
                            body.getBoolean("idempotent_replay")))
                }.getOrElse {
                    ApiResult.Failed("Unreadable server response.")
                }
            }
        }
    }
}
