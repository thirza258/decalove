package com.decalove.app.presentation.library

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.decalove.app.core.common.AppResult
import com.decalove.app.core.network.AssetUrlResolver
import com.decalove.app.core.network.NetworkMonitor
import com.decalove.app.domain.model.LibraryGame
import com.decalove.app.domain.repository.StoryRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.launchIn
import kotlinx.coroutines.flow.onEach
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

data class LibraryUiState(
    val loading: Boolean = true,
    val refreshing: Boolean = false,
    val games: List<LibraryGame> = emptyList(),
    val online: Boolean = true,
    val message: String? = null,
    val deletingId: String? = null,
)

@HiltViewModel
class LibraryViewModel @Inject constructor(
    private val repository: StoryRepository,
    private val networkMonitor: NetworkMonitor,
    private val assets: AssetUrlResolver,
) : ViewModel() {
    private val _ui = MutableStateFlow(LibraryUiState(online = networkMonitor.online.value))
    val ui = _ui.asStateFlow()

    init {
        repository.observeLibrary()
            .onEach { games -> _ui.update { it.copy(games = games, loading = false) } }
            .launchIn(viewModelScope)
        networkMonitor.online
            .onEach { online -> _ui.update { it.copy(online = online) } }
            .launchIn(viewModelScope)
        refresh()
    }

    fun refresh() {
        if (_ui.value.refreshing) return
        viewModelScope.launch {
            _ui.update { it.copy(refreshing = true) }
            when (val result = repository.refreshLibrary()) {
                is AppResult.Success -> _ui.update { it.copy(message = null) }
                is AppResult.Failure -> _ui.update { state ->
                    state.copy(
                        message = if (state.games.isEmpty()) result.error.message
                        else "Showing this device's saved library.",
                    )
                }
            }
            _ui.update { it.copy(refreshing = false, loading = false) }
        }
    }

    fun delete(gameId: String) {
        if (_ui.value.deletingId != null) return
        viewModelScope.launch {
            _ui.update { it.copy(deletingId = gameId) }
            when (val result = repository.deleteGame(gameId)) {
                is AppResult.Success -> _ui.update { it.copy(message = "Story removed.") }
                is AppResult.Failure -> _ui.update { it.copy(message = result.error.message) }
            }
            _ui.update { it.copy(deletingId = null) }
        }
    }

    fun clearMessage() = _ui.update { it.copy(message = null) }

    fun coverCandidates(locationId: String?): List<String> =
        assets.staticBackgroundCandidates(locationId)
}