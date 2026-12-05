package com.decalove.app.data.preferences

import android.content.Context
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.core.emptyPreferences
import com.decalove.app.core.common.AppLog
import com.decalove.app.core.datastore.settingsDataStore
import com.decalove.app.domain.model.Route
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton

data class UserPreferences(
    val textSpeedCps: Int = 45,
    val autoPlay: Boolean = false,
    val autoPlayDelayMs: Int = 1800,
    val fontScale: Float = 1f,
    val dialogueOpacity: Float = 0.78f,
    val highContrast: Boolean = false,
    val reducedMotion: Boolean = false,
    val textOnlyMode: Boolean = false,
    val haptics: Boolean = true,
    val leftHanded: Boolean = false,
    val skipRead: Boolean = true,
    val playerName: String = "",
    val pronouns: String = "they/them",
    val tone: String = "warm",
    val route: Route = Route.SINGLE,
) {
    val textDelayMs: Long get() = (1000L / textSpeedCps.coerceIn(10, 120))
}

@Singleton
class UserPreferencesRepository @Inject constructor(
    @ApplicationContext context: Context,
) {
    private val store = context.settingsDataStore
    private val keys = Keys

    val preferences: Flow<UserPreferences> = store.data
        .catch { error ->
            if (error is IOException) AppLog.w(TAG, "could not read preferences") else throw error
            emit(emptyPreferences())
        }
        .map(::read)
        .distinctUntilChanged()

    suspend fun setTextSpeed(cps: Int) = edit { it[keys.textSpeed] = cps.coerceIn(10, 120) }

    suspend fun setAutoPlay(enabled: Boolean) = edit { it[keys.autoPlay] = enabled }

    suspend fun setAutoPlayDelay(ms: Int) = edit { it[keys.autoPlayDelay] = ms.coerceIn(800, 8000) }

    suspend fun setFontScale(scale: Float) = edit { it[keys.fontScale] = scale.coerceIn(0.85f, 1.5f) }

    suspend fun setDialogueOpacity(opacity: Float) =
        edit { it[keys.dialogueOpacity] = opacity.coerceIn(0.4f, 0.96f) }

    suspend fun setHighContrast(enabled: Boolean) = edit { it[keys.highContrast] = enabled }

    suspend fun setReducedMotion(enabled: Boolean) = edit { it[keys.reducedMotion] = enabled }

    suspend fun setTextOnlyMode(enabled: Boolean) = edit { it[keys.textOnly] = enabled }

    suspend fun setHaptics(enabled: Boolean) = edit { it[keys.haptics] = enabled }

    suspend fun setLeftHanded(enabled: Boolean) = edit { it[keys.leftHanded] = enabled }

    suspend fun setSkipRead(enabled: Boolean) = edit { it[keys.skipRead] = enabled }

    suspend fun setSetupDefaults(name: String, pronouns: String, tone: String, route: Route) = edit {
        it[keys.playerName] = name.take(40)
        it[keys.pronouns] = pronouns.take(40)
        it[keys.tone] = tone.take(60)
        it[keys.route] = route.apiValue
    }

    private fun read(prefs: Preferences) = UserPreferences(
        textSpeedCps = (prefs[keys.textSpeed] ?: 45).coerceIn(10, 120),
        autoPlay = prefs[keys.autoPlay] ?: false,
        autoPlayDelayMs = (prefs[keys.autoPlayDelay] ?: 1800).coerceIn(800, 8000),
        fontScale = (prefs[keys.fontScale] ?: 1f).coerceIn(0.85f, 1.5f),
        dialogueOpacity = (prefs[keys.dialogueOpacity] ?: 0.78f).coerceIn(0.4f, 0.96f),
        highContrast = prefs[keys.highContrast] ?: false,
        reducedMotion = prefs[keys.reducedMotion] ?: false,
        textOnlyMode = prefs[keys.textOnly] ?: false,
        haptics = prefs[keys.haptics] ?: true,
        leftHanded = prefs[keys.leftHanded] ?: false,
        skipRead = prefs[keys.skipRead] ?: true,
        playerName = prefs[keys.playerName].orEmpty(),
        pronouns = prefs[keys.pronouns] ?: "they/them",
        tone = prefs[keys.tone] ?: "warm",
        route = Route.from(prefs[keys.route]),
    )

    private suspend fun edit(block: (androidx.datastore.preferences.core.MutablePreferences) -> Unit) {
        store.edit { block(it) }
    }

    private object Keys {
        val textSpeed = intPreferencesKey("text_speed_cps")
        val autoPlay = booleanPreferencesKey("auto_play")
        val autoPlayDelay = intPreferencesKey("auto_play_delay_ms")
        val fontScale = floatPreferencesKey("font_scale")
        val dialogueOpacity = floatPreferencesKey("dialogue_opacity")
        val highContrast = booleanPreferencesKey("high_contrast")
        val reducedMotion = booleanPreferencesKey("reduced_motion")
        val textOnly = booleanPreferencesKey("text_only")
        val haptics = booleanPreferencesKey("haptics")
        val leftHanded = booleanPreferencesKey("left_handed")
        val skipRead = booleanPreferencesKey("skip_read")
        val playerName = stringPreferencesKey("player_name")
        val pronouns = stringPreferencesKey("pronouns")
        val tone = stringPreferencesKey("tone")
        val route = stringPreferencesKey("route")
    }

    private companion object {
        const val TAG = "Preferences"
    }
}