package com.decalove.app.core.network

import android.content.Context
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import com.decalove.app.BuildConfig
import com.decalove.app.core.common.AppLog
import com.decalove.app.core.datastore.settingsDataStore
import com.decalove.app.di.ApplicationScope
import com.decalove.app.di.IoDispatcher
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton

/**
 * The one mutable network setting. `currentBaseUrl` is read by the OkHttp interceptor on
 * every call, so changing the server takes effect without rebuilding Retrofit.
 */
@Singleton
class ServerConfigStore @Inject constructor(
    @ApplicationContext context: Context,
    @ApplicationScope scope: CoroutineScope,
    @IoDispatcher io: kotlinx.coroutines.CoroutineDispatcher,
) {
    private val dataStore = context.settingsDataStore
    private val key = stringPreferencesKey("server_base_url")

    @Volatile
    var currentBaseUrl: String = ServerUrl.normalize(BuildConfig.API_BASE) ?: BuildConfig.API_BASE
        private set

    private val ready = CompletableDeferred<Unit>()

    val baseUrl: Flow<String> = dataStore.data
        .catch { error ->
            if (error is IOException) AppLog.w(TAG, "could not read server setting") else throw error
            emit(androidx.datastore.preferences.core.emptyPreferences())
        }
        .map { prefs -> effective(prefs[key]) }
        .distinctUntilChanged()

    init {
        scope.launch(io) {
            baseUrl.collect {
                currentBaseUrl = it
                if (!ready.isCompleted) ready.complete(Unit)
            }
        }
    }

    /**
     * Wait for the persisted override to be read before the first request. DataStore is
     * asynchronous; without this, a cold start could send one request to the build
     * default even though the player configured another server.
     */
    suspend fun awaitReady() {
        withTimeoutOrNull(2_000) { ready.await() }
    }

    suspend fun setBaseUrl(raw: String): Boolean {
        if (!BuildConfig.ALLOW_SERVER_OVERRIDE) return false
        val normalized = ServerUrl.normalize(raw) ?: return false
        if (!BuildConfig.DEBUG && !normalized.startsWith("https://")) return false
        dataStore.edit { it[key] = normalized }
        currentBaseUrl = normalized
        return true
    }

    suspend fun reset() {
        dataStore.edit { it.remove(key) }
        currentBaseUrl = ServerUrl.normalize(BuildConfig.API_BASE) ?: BuildConfig.API_BASE
    }

    private fun effective(stored: String?): String {
        val fallback = ServerUrl.normalize(BuildConfig.API_BASE) ?: BuildConfig.API_BASE
        if (!BuildConfig.ALLOW_SERVER_OVERRIDE) return fallback
        return stored?.let(ServerUrl::normalize) ?: fallback
    }

    private companion object {
        const val TAG = "ServerConfig"
    }
}