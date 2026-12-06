package com.decalove.app.presentation.characters

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.decalove.app.core.common.AppResult
import com.decalove.app.core.network.AssetUrlResolver
import com.decalove.app.domain.model.CharacterStanding
import com.decalove.app.domain.model.GameState
import com.decalove.app.domain.model.World
import com.decalove.app.domain.repository.StoryRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

data class CharactersUiState(
    val loading: Boolean = true,
    val world: World? = null,
    val game: GameState? = null,
    val error: String? = null,
) {
    fun standing(id: String): CharacterStanding? = game?.characters?.get(id)
}

@HiltViewModel
class CharactersViewModel @Inject constructor(
    private val repository: StoryRepository,
    val assets: AssetUrlResolver,
) : ViewModel() {
    private val _ui = MutableStateFlow(CharactersUiState())
    val ui = _ui.asStateFlow()

    init {
        load()
    }

    fun load() {
        viewModelScope.launch {
            _ui.update { it.copy(loading = true, error = null) }
            val cached = repository.cachedWorld()
            if (cached != null) _ui.update { it.copy(world = cached) }
            val remote = repository.world()
            when (remote) {
                is AppResult.Success -> _ui.update { it.copy(world = remote.data) }
                is AppResult.Failure -> if (cached == null) {
                    _ui.update { it.copy(error = remote.error.message) }
                }
            }
            val latest = repository.latestCachedGame()
            if (latest != null) _ui.update { it.copy(game = latest) }
            _ui.update { it.copy(loading = false) }
        }
    }

    fun spriteFor(id: String, expression: String? = null): String? =
        assets.staticSprite(id, expression)
}