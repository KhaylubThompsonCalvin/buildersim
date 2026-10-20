// Server address + device credential in EncryptedSharedPreferences
// (Android Keystore-backed). The bsd_ secret is never hardcoded,
// logged, or stored in plain preferences.
package ai.manors.buildersimcapture.core

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

object CredentialStore {
    private const val FILE = "buildersim_capture_secure"

    private fun prefs(context: Context) = EncryptedSharedPreferences.create(
        context, FILE,
        MasterKey.Builder(context)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM)

    fun save(context: Context, baseUrl: String, credential: String) {
        prefs(context).edit()
            .putString("base_url", baseUrl.trim())
            .putString("credential", credential.trim())
            .apply()
    }

    fun baseUrl(context: Context): String? =
        prefs(context).getString("base_url", null)?.takeIf { it.isNotEmpty() }

    fun credential(context: Context): String? =
        prefs(context).getString("credential", null)
            ?.takeIf { it.startsWith("bsd_") }

    fun client(context: Context): ApiClient? {
        val url = baseUrl(context) ?: return null
        val token = credential(context) ?: return null
        return ApiClient(url, token)
    }
}
