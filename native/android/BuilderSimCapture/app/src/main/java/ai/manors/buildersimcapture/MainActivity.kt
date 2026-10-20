// BuilderSim Capture (Android): settings -> job selection -> AR
// measurement -> review -> upload. Deliberately minimal; every state is
// honest and the server's trust rules are restated where they matter.
package ai.manors.buildersimcapture

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import ai.manors.buildersimcapture.ar.MeasureActivity
import ai.manors.buildersimcapture.core.*
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private var capability by mutableStateOf(Capability.CHECKING)

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()) { refreshCapability() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { MaterialTheme { AppRoot() } }
    }

    override fun onResume() {
        super.onResume()
        refreshCapability()
    }

    private fun refreshCapability() {
        capability = when {
            ContextCompat.checkSelfPermission(
                this, Manifest.permission.CAMERA) !=
                PackageManager.PERMISSION_GRANTED ->
                Capability.CAMERA_PERMISSION_MISSING
            else -> ArCoreGate.availability(this)
        }
    }

    @Composable
    fun AppRoot() {
        var screen by remember { mutableStateOf("home") }
        var selectedJob by remember { mutableStateOf<ContractJob?>(null) }
        when (screen) {
            "home" -> HomeScreen(
                capability = capability,
                onRequestPermission = {
                    permissionLauncher.launch(Manifest.permission.CAMERA)
                },
                onInstallArCore = { ArCoreGate.requestInstall(this) },
                onSettings = { screen = "settings" },
                onPickJob = { screen = "jobs" },
                onAccuracyLog = { screen = "accuracy" })
            "settings" -> SettingsScreen(onDone = { screen = "home" })
            "jobs" -> JobsScreen(onPicked = { job ->
                selectedJob = job
                startActivity(Intent(this, MeasureActivity::class.java)
                    .putExtra("job_slug", job.slug)
                    .putExtra("job_name", job.name))
                screen = "home"
            }, onBack = { screen = "home" })
            "accuracy" -> AccuracyInfoScreen(onBack = { screen = "home" })
        }
    }
}

@Composable
fun HomeScreen(capability: Capability, onRequestPermission: () -> Unit,
               onInstallArCore: () -> Unit, onSettings: () -> Unit,
               onPickJob: () -> Unit, onAccuracyLog: () -> Unit) {
    Column(Modifier.padding(20.dp),
           verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("BuilderSim Capture",
             style = MaterialTheme.typography.headlineSmall)
        when (capability) {
            Capability.READY, Capability.CHECKING -> {
                Button(onClick = onPickJob) { Text("Measure for a job") }
                if (capability == Capability.CHECKING)
                    Text("Checking ARCore availability...")
            }
            Capability.CAMERA_PERMISSION_MISSING -> {
                Text("Camera permission is required to measure.")
                Button(onClick = onRequestPermission) {
                    Text("Grant camera permission")
                }
            }
            Capability.ARCORE_NEEDS_INSTALL -> {
                Text("Google Play Services for AR needs to be installed "
                     + "or updated.")
                Button(onClick = onInstallArCore) { Text("Install") }
            }
            Capability.ARCORE_UNSUPPORTED -> Text(
                "This phone does not support ARCore. Measurements can "
                + "still be entered by hand in BuilderSim itself.")
            Capability.DEPTH_UNSUPPORTED -> Text(
                "This phone supports ARCore but not the Depth API. "
                + "BuilderSim Capture will not pretend depth exists; "
                + "hit accuracy may be reduced and is labeled honestly.")
        }
        OutlinedButton(onClick = onSettings) { Text("Settings") }
        OutlinedButton(onClick = onAccuracyLog) {
            Text("Physical test log (owner acceptance)")
        }
        Text("Every value you send lands UNVERIFIED in BuilderSim until "
             + "the contractor confirms or corrects it.",
             style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
fun SettingsScreen(onDone: () -> Unit) {
    val context = androidx.compose.ui.platform.LocalContext.current
    var baseUrl by remember {
        mutableStateOf(CredentialStore.baseUrl(context) ?: "")
    }
    var credential by remember { mutableStateOf("") }
    Column(Modifier.padding(20.dp),
           verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Settings", style = MaterialTheme.typography.headlineSmall)
        OutlinedTextField(value = baseUrl, onValueChange = { baseUrl = it },
            label = { Text("Server URL") }, singleLine = true)
        OutlinedTextField(value = credential,
            onValueChange = { credential = it },
            label = { Text("Device credential (bsd_...)") },
            singleLine = true)
        Text("Issued once at /admin/devices; stored encrypted on this "
             + "phone; never a login.",
             style = MaterialTheme.typography.bodySmall)
        Button(onClick = {
            CredentialStore.save(context, baseUrl, credential)
            onDone()
        }) { Text("Save") }
    }
}

@Composable
fun JobsScreen(onPicked: (ContractJob) -> Unit, onBack: () -> Unit) {
    val context = androidx.compose.ui.platform.LocalContext.current
    var jobs by remember { mutableStateOf<List<ContractJob>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) {
        val client = CredentialStore.client(context)
        if (client == null) {
            error = "Enter the server address and device credential in Settings."
        } else scope.launch {
            when (val result = client.jobs()) {
                is ApiResult.Ok -> {
                    jobs = result.value
                    if (jobs.isEmpty()) error =
                        "No jobs on the server yet. Create one in BuilderSim first."
                }
                is ApiResult.Failed -> error = result.message
            }
        }
    }
    Column(Modifier.padding(20.dp)) {
        Text("Choose a job", style = MaterialTheme.typography.headlineSmall)
        error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        LazyColumn {
            items(jobs) { job ->
                TextButton(onClick = { onPicked(job) }) {
                    Text("${job.name}  (${job.slug} · ${job.status})")
                }
            }
        }
        OutlinedButton(onClick = onBack) { Text("Back") }
    }
}

@Composable
fun AccuracyInfoScreen(onBack: () -> Unit) {
    Column(Modifier.padding(20.dp),
           verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("Physical test log",
             style = MaterialTheme.typography.headlineSmall)
        Text("The owner acceptance runbook "
             + "(docs/owner/native-measurement-android-physical-"
             + "acceptance.md) records reference-vs-ARCore comparisons "
             + "on a REAL device. The review screen offers 'Log for "
             + "acceptance test' after each capture; entries export as "
             + "CSV from there. No accuracy threshold is built in: that "
             + "policy is an owner decision.")
        Text("Device: ${Build.MANUFACTURER} ${Build.MODEL}, Android "
             + Build.VERSION.RELEASE)
        OutlinedButton(onClick = onBack) { Text("Back") }
    }
}
