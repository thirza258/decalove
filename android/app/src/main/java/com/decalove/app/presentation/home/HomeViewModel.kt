package com.decalove.app.presentation.home

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.decalove.app.core.common.AppResult
import com.decalove.app.core.network.AssetUrlResolver
import com.decalove.app.core.network.NetworkMonitor
import com.decalove.app.domain.model.LibraryGame
import com.decalove.app.domain.model.World
import com.decalove.app.domain.repository.StoryRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.launchIn
import kotlinx.coroutines.flow.onEach
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

data class HomeUiState(
    val loading: Boolean = true,
    val refreshing: Boolean = false,
    val world: World? = null,
    val library: List<LibraryGame> = emptyList(),
    val online: Boolean = true,
    val message: String? = null,
) {
    val latestGame: LibraryGame?
        get() = library.firstOrNull { !it.ended } ?: library.firstOrNull()
}

@HiltViewModel
class HomeViewModel @Inject constructor(
    private val repository: StoryRepository,
    private val networkMonitor: NetworkMonitor,
    private val assets: AssetUrlResolver,
) : ViewModel() {
    private val _ui = MutableStateFlow(HomeUiState(online = networkMonitor.online.value))
    val ui = _ui.asStateFlow()

    init {
        repository.observeLibrary()
            .onEach { library -> _ui.update { it.copy(library = library) } }
            .launchIn(viewModelScope)
        var wasOnline = networkMonitor.online.value
        networkMonitor.online
            .onEach { online ->
                _ui.update { it.copy(online = online) }
                if (online && !wasOnline) load()
                wasOnline = online
            }
            .launchIn(viewModelScope)
        load()
    }

    fun load() {
        if (_ui.value.refreshing) return
        viewModelScope.launch {
            _ui.update { it.copy(refreshing = true, message = null) }
            val cachedWorld = repository.cachedWorld()
            if (cachedWorld != null) {
                _ui.update { it.copy(world = cachedWorld) }
            }
            when (val world = repository.world()) {
                is AppResult.Success -> _ui.update { it.copy(world = world.data) }
                is AppResult.Failure -> {
                    if (cachedWorld == null) {
                        _ui.update { state ->
                            state.copy(
                                message = "The story service is not answering. Saved stories can still be read.",
                            )
                        }
                    }
                }
            }
            when (val refreshed = repository.refreshLibrary()) {
                is AppResult.Success -> Unit
                is AppResult.Failure -> _ui.update { state ->
                    if (state.library.isEmpty()) {
                        state.copy(message = refreshed.error.message)
                    } else {
                        state.copy(message = "Showing the stories saved on this device.")
                    }
                }
            }
            _ui.update { it.copy(loading = false, refreshing = false) }
        }
    }

    fun clearMessage() = _ui.update { it.copy(message = null) }

    fun backgroundUrl(): String? {
        val world = _ui.value.world ?: return null
        return assets.staticBackground(world.openingLocation)
    }

    fun backgroundCandidates(): List<String> {
        val world = _ui.value.world ?: return emptyList()
        return assets.staticBackgroundCandidates(world.openingLocation)
    }

    fun locationCandidates(locationId: String?): List<String> =
        assets.staticBackgroundCandidates(locationId)
}