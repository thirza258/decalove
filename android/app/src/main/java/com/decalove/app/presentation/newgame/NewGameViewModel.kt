package com.decalove.app.presentation.newgame

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.decalove.app.core.common.AppResult
import com.decalove.app.core.network.AssetUrlResolver
import com.decalove.app.core.network.NetworkMonitor
import com.decalove.app.data.preferences.UserPreferencesRepository
import com.decalove.app.domain.model.Route
import com.decalove.app.domain.model.World
import com.decalove.app.domain.repository.NewGameProfile
import com.decalove.app.domain.repository.StoryRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

data class NewGameUiState(
    val loading: Boolean = true,
    val name: String = "",
    val pronouns: String = "they/them",
    val tone: String = "warm",
    val route: Route = Route.SINGLE,
    val romanceFocus: String? = null,
    val world: World? = null,
    val busy: Boolean = false,
    val error: String? = null,
    val createdGameId: String? = null,
    val online: Boolean = true,
)

@HiltViewModel
class NewGameViewModel @Inject constructor(
    private val repository: StoryRepository,
    private val preferencesRepository: UserPreferencesRepository,
    private val networkMonitor: NetworkMonitor,
    private val assets: AssetUrlResolver,
) : ViewModel() {
    private val _ui = MutableStateFlow(NewGameUiState(online = networkMonitor.online.value))
    val ui = _ui.asStateFlow()

    init {
        viewModelScope.launch {
            val defaults = preferencesRepository.preferences.first()
            _ui.update {
                it.copy(
                    name = defaults.playerName,
                    pronouns = defaults.pronouns,
                    tone = defaults.tone,
                    route = defaults.route,
                )
            }
            val cached = repository.cachedWorld()
            if (cached != null) _ui.update { it.copy(world = cached, loading = false) }
            when (val world = repository.world()) {
                is AppResult.Success -> _ui.update { it.copy(world = world.data, loading = false) }
                is AppResult.Failure -> _ui.update {
                    it.copy(
                        loading = false,
                        error = if (it.world == null) "Connect to the story service to begin a new story." else it.error,
                    )
                }
            }
            networkMonitor.online.collect { online -> _ui.update { it.copy(online = online) } }
        }
    }

    fun setName(value: String) = _ui.update { it.copy(name = value.take(40), error = null) }
    fun setPronouns(value: String) = _ui.update { it.copy(pronouns = value.take(40)) }
    fun setTone(value: String) = _ui.update { it.copy(tone = value.take(60)) }
    fun setRoute(value: Route) = _ui.update { it.copy(route = value) }
    fun setRomanceFocus(value: String?) = _ui.update { it.copy(romanceFocus = value) }
    fun clearError() = _ui.update { it.copy(error = null) }

    fun create() {
        val current = _ui.value
        if (current.busy) return
        if (!current.online) {
            _ui.update { it.copy(error = "A new story needs a connection to the story service.") }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(busy = true, error = null) }
            val profile = NewGameProfile(
                name = current.name.trim().ifBlank { "You" },
                pronouns = current.pronouns,
                tone = current.tone,
                route = current.route,
                romanceFocus = current.romanceFocus,
            )
            when (val result = repository.createGame(profile)) {
                is AppResult.Success -> {
                    preferencesRepository.setSetupDefaults(
                        profile.name,
                        profile.pronouns,
                        profile.tone,
                        profile.route,
                    )
                    _ui.update {
                        it.copy(busy = false, createdGameId = result.data.gameId)
                    }
                }
                is AppResult.Failure -> _ui.update {
                    it.copy(busy = false, error = result.error.message)
                }
            }
        }
    }

    fun consumeCreatedGame() = _ui.update { it.copy(createdGameId = null) }

    fun backgroundCandidates(): List<String> {
        val world = _ui.value.world ?: return emptyList()
        return assets.staticBackgroundCandidates(world.openingLocation)
    }
}