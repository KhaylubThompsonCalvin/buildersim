// The human gate BEFORE upload: every span visible with source, method,
// unit, value, and verification status; confirm, edit (marked), or
// discard. Also feeds the physical-acceptance log (owner tests).
package ai.manors.buildersimcapture.ar

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ai.manors.buildersimcapture.core.*
import kotlinx.coroutines.launch
import java.util.UUID

class ReviewActivity : ComponentActivity() {
    companion object {
        private var handoff: List<MeasurementDraft> = emptyList()
        private var handoffCapture: UUID = UUID.randomUUID()
        private var handoffDeviceInfo: String = ""

        fun launch(from: Activity, jobSlug: String, jobName: String,
                   captureId: UUID, drafts: List<MeasurementDraft>,
                   deviceInfo: String) {
            handoff = drafts.map { it.copy() }
            handoffCapture = captureId
            handoffDeviceInfo = deviceInfo
            from.startActivity(
                Intent(from, ReviewActivity::class.java)
                    .putExtra("job_slug", jobSlug)
                    .putExtra("job_name", jobName))
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val jobSlug = intent.getStringExtra("job_slug") ?: ""
        val jobName = intent.getStringExtra("job_name") ?: jobSlug
        setContent {
            MaterialTheme {
                ReviewScreen(jobSlug, jobName, handoff.toMutableList(),
                             handoffCapture, handoffDeviceInfo)
            }
        }
    }
}

@Composable
fun ReviewScreen(jobSlug: String, jobName: String,
                 initial: MutableList<MeasurementDraft>,
                 captureId: UUID, deviceInfo: String) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val drafts = remember { mutableStateListOf(*initial.toTypedArray()) }
    var resultText by remember { mutableStateOf<String?>(null) }
    var errorText by remember { mutableStateOf<String?>(null) }
    var uploading by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    Column(Modifier.padding(16.dp),
           verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Review · $jobName",
             style = MaterialTheme.typography.headlineSmall)
        Text("Source: Android ARCore Depth · unit ft (3 decimals) · "
             + "Status on server: Not yet verified until confirmed in "
             + "BuilderSim.", style = MaterialTheme.typography.bodySmall)
        LazyColumn(Modifier.weight(1f)) {
            itemsIndexed(drafts) { index, draft ->
                Row(verticalAlignment =
                        androidx.compose.ui.Alignment.CenterVertically) {
                    Checkbox(checked = draft.included,
                        onCheckedChange = {
                            drafts[index] = draft.copy(included = it)
                        })
                    Column(Modifier.weight(1f)) {
                        Text(draft.label)
                        Text("ARCore · ${draft.confidence}"
                             + if (draft.corrected) " · edited" else "",
                             style = MaterialTheme.typography.bodySmall)
                    }
                    OutlinedTextField(
                        value = draft.valueFeet,
                        onValueChange = { newValue ->
                            drafts[index] = draft.copy(
                                valueFeet = newValue, corrected = true)
                        },
                        label = { Text("ft") },
                        modifier = Modifier.width(110.dp))
                }
            }
        }
        Button(enabled = !uploading && drafts.any { it.included },
               onClick = {
            val client = CredentialStore.client(context)
            if (client == null) {
                errorText = "Enter server address and credential in Settings."
                return@Button
            }
            uploading = true
            errorText = null
            scope.launch {
                val submission = Normalizer.submission(
                    drafts.toList(), captureId, deviceInfo)
                when (val result = client.upload(submission, jobSlug)) {
                    is ApiResult.Ok -> resultText =
                        if (result.value.idempotentReplay)
                            "Already uploaded earlier (idempotent): " +
                            "session ${result.value.session}"
                        else "Uploaded ${result.value.accepted} " +
                            "measurement(s), session " +
                            "${result.value.session}. Confirm them on " +
                            "the BuilderSim measure page."
                    is ApiResult.Failed -> errorText = result.message
                }
                uploading = false
            }
        }) { Text(if (uploading) "Uploading..." else "Send to BuilderSim") }
        resultText?.let {
            Text(it, color = MaterialTheme.colorScheme.primary)
        }
        errorText?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        Text("Physical acceptance: record each span against a tape or "
             + "laser reference in the owner runbook; export the log as "
             + "CSV with AccuracyLog.toCsv (no built-in pass threshold: "
             + "owner decision).",
             style = MaterialTheme.typography.bodySmall)
    }
}
