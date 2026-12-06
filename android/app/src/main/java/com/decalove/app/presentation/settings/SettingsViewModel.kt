package com.decalove.app.presentation.settings

import android.content.Context
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import coil.imageLoader
import com.decalove.app.BuildConfig
import com.decalove.app.core.common.AppResult
import com.decalove.app.core.network.NetworkMonitor
import com.decalove.app.core.network.ServerConfigStore
import com.decalove.app.data.preferences.UserPreferences
import com.decalove.app.data.preferences.UserPreferencesRepository
import com.decalove.app.domain.model.Health
import com.decalove.app.domain.model.Route
import com.decalove.app.domain.repository.StoryRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.launchIn
import kotlinx.coroutines.flow.onEach
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import javax.inject.Inject

data class SettingsUiState(
    val checkingServer: Boolean = false,
    val health: Health? = null,
    val serverUrl: String = BuildConfig.API_BASE,
    val online: Boolean = true,
    val message: String? = null,
    val clearing: Boolean = false,
)

@HiltViewModel
class SettingsViewModel @Inject constructor(
    private val preferencesRepository: UserPreferencesRepository,
    private val serverConfig: ServerConfigStore,
    private val repository: StoryRepository,
    networkMonitor: NetworkMonitor,
    @ApplicationContext private val context: Context,
) : ViewModel() {
    val preferences: StateFlow<UserPreferences> = preferencesRepository.preferences.stateIn(
        viewModelScope,
        SharingStarted.WhileSubscribed(5_000),
        UserPreferences(),
    )

    private val _ui = MutableStateFlow(SettingsUiState(online = networkMonitor.online.value))
    val ui = _ui.asStateFlow()

    init {
        serverConfig.baseUrl
            .onEach { url -> _ui.update { it.copy(serverUrl = url) } }
            .launchIn(viewModelScope)
        networkMonitor.online
            .onEach { online -> _ui.update { it.copy(online = online) } }
            .launchIn(viewModelScope)
        checkServer()
    }

    fun checkServer() {
        if (_ui.value.checkingServer) return
        viewModelScope.launch {
            _ui.update { it.copy(checkingServer = true, message = null) }
            when (val result = repository.health()) {
                is AppResult.Success -> _ui.update { it.copy(health = result.data) }
                is AppResult.Failure -> _ui.update {
                    it.copy(
                        health = null,
                        message = "Server check failed: ${result.error.message}",
                    )
                }
            }
            _ui.update { it.copy(checkingServer = false) }
        }
    }

    fun setServerUrl(raw: String) {
        if (!BuildConfig.ALLOW_SERVER_OVERRIDE) return
        viewModelScope.launch {
            val saved = serverConfig.setBaseUrl(raw)
            _ui.update {
                it.copy(
                    message = if (saved) "Server changed. Checking…"
                    else "Enter a full http(s) URL without credentials or a query.",
                )
            }
            if (saved) checkServer()
        }
    }

    fun resetServer() {
        viewModelScope.launch {
            serverConfig.reset()
            _ui.update { it.copy(message = "Server reset to the build default.") }
            checkServer()
        }
    }

    fun clearCache() {
        if (_ui.value.clearing) return
        viewModelScope.launch {
            _ui.update { it.copy(clearing = true) }
            repository.clearStoryCache()
            withContext(Dispatchers.IO) {
                runCatching {
                    context.imageLoader.diskCache?.clear()
                    context.imageLoader.memoryCache?.clear()
                }
            }
            _ui.update {
                it.copy(
                    clearing = false,
                    message = "Saved pages and cached images cleared. Stories on the server are untouched.",
                )
            }
        }
    }

    fun setTextSpeed(value: Int) = viewModelScope.launch { preferencesRepository.setTextSpeed(value) }
    fun setAutoPlay(value: Boolean) = viewModelScope.launch { preferencesRepository.setAutoPlay(value) }
    fun setAutoPlayDelay(value: Int) = viewModelScope.launch { preferencesRepository.setAutoPlayDelay(value) }
    fun setFontScale(value: Float) = viewModelScope.launch { preferencesRepository.setFontScale(value) }
    fun setDialogueOpacity(value: Float) = viewModelScope.launch { preferencesRepository.setDialogueOpacity(value) }
    fun setHighContrast(value: Boolean) = viewModelScope.launch { preferencesRepository.setHighContrast(value) }
    fun setReducedMotion(value: Boolean) = viewModelScope.launch { preferencesRepository.setReducedMotion(value) }
    fun setTextOnly(value: Boolean) = viewModelScope.launch { preferencesRepository.setTextOnlyMode(value) }
    fun setHaptics(value: Boolean) = viewModelScope.launch { preferencesRepository.setHaptics(value) }
    fun setLeftHanded(value: Boolean) = viewModelScope.launch { preferencesRepository.setLeftHanded(value) }
    fun setSkipRead(value: Boolean) = viewModelScope.launch { preferencesRepository.setSkipRead(value) }
    fun setRoute(route: Route) = viewModelScope.launch {
        preferencesRepository.setSetupDefaults(
            name = preferences.value.playerName,
            pronouns = preferences.value.pronouns,
            tone = preferences.value.tone,
            route = route,
        )
    }

    fun clearMessage() = _ui.update { it.copy(message = null) }
}