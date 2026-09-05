// Honest capability gate. Never pretends depth exists when it does
// not, and never falls back to fake metric measurement.
package ai.manors.buildersimcapture.core

import android.app.Activity
import com.google.ar.core.ArCoreApk
import com.google.ar.core.Config
import com.google.ar.core.Session

enum class Capability {
    READY,                    // ARCore + depth + permission all present
    ARCORE_UNSUPPORTED,
    ARCORE_NEEDS_INSTALL,     // Play Services for AR install/updating
    DEPTH_UNSUPPORTED,
    CAMERA_PERMISSION_MISSING,
    CHECKING,
}

object ArCoreGate {
    /** VERIFIED pattern: ArCoreApk availability check; may transiently
     *  report UNKNOWN_CHECKING and should be re-queried. */
    fun availability(activity: Activity): Capability {
        return when (ArCoreApk.getInstance().checkAvailability(activity)) {
            ArCoreApk.Availability.SUPPORTED_INSTALLED -> Capability.READY
            ArCoreApk.Availability.SUPPORTED_APK_TOO_OLD,
            ArCoreApk.Availability.SUPPORTED_NOT_INSTALLED ->
                Capability.ARCORE_NEEDS_INSTALL
            ArCoreApk.Availability.UNKNOWN_CHECKING,
            ArCoreApk.Availability.UNKNOWN_TIMED_OUT,
            ArCoreApk.Availability.UNKNOWN_ERROR -> Capability.CHECKING
            else -> Capability.ARCORE_UNSUPPORTED
        }
    }

    /** VERIFIED pattern: requestInstall must be called until INSTALLED. */
    fun requestInstall(activity: Activity): Boolean = try {
        ArCoreApk.getInstance().requestInstall(activity, true) ==
            ArCoreApk.InstallStatus.INSTALLED
    } catch (_: Exception) { false }

    /** VERIFIED: session.isDepthModeSupported(Config.DepthMode.AUTOMATIC).
     *  Depth is DISABLED by default; enable only when supported. Returns
     *  whether depth is active after configuration. */
    fun configureDepth(session: Session): Boolean {
        val config = session.config
        val supported =
            session.isDepthModeSupported(Config.DepthMode.AUTOMATIC)
        config.depthMode = if (supported) Config.DepthMode.AUTOMATIC
                           else Config.DepthMode.DISABLED
        session.configure(config)
        return supported
    }
}
