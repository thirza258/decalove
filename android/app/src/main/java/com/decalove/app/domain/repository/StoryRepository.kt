package com.decalove.app.domain.repository

import com.decalove.app.core.common.AppResult
import com.decalove.app.domain.model.Accepted
import com.decalove.app.domain.model.CachedPending
import com.decalove.app.domain.model.CachedPlayback
import com.decalove.app.domain.model.Delivery
import com.decalove.app.domain.model.GameState
import com.decalove.app.domain.model.Health
import com.decalove.app.domain.model.LibraryGame
import com.decalove.app.domain.model.Route
import com.decalove.app.domain.model.StoryStep
import com.decalove.app.domain.model.World
import com.decalove.app.domain.playback.LogEntry
import com.decalove.app.domain.playback.Stage
import kotlinx.coroutines.flow.Flow

data class NewGameProfile(
    val name: String,
    val pronouns: String,
    val tone: String,
    val route: Route,
    val romanceFocus: String? = null,
)

interface StoryRepository {
    fun observeLibrary(): Flow<List<LibraryGame>>

    suspend fun cachedWorld(): World?
    suspend fun cachedGame(gameId: String): GameState?
    suspend fun latestCachedGame(): GameState?
    suspend fun loadCachedPlayback(gameId: String): CachedPlayback?

    suspend fun world(): AppResult<World>
    suspend fun health(): AppResult<Health>
    suspend fun createGame(profile: NewGameProfile): AppResult<GameState>
    suspend fun getGame(gameId: String): AppResult<GameState>
    suspend fun refreshLibrary(): AppResult<Unit>
    suspend fun deleteGame(gameId: String): AppResult<Unit>

    suspend fun fetchBatch(
        gameId: String,
        waitMs: Int,
        afterIndex: Int?,
    ): AppResult<Delivery>

    suspend fun submitAction(
        gameId: String,
        text: String,
        stepId: String?,
        requestId: String,
    ): AppResult<Accepted>

    suspend fun submitChoice(
        gameId: String,
        stepId: String,
        choiceId: String,
        requestId: String,
    ): AppResult<Accepted>

    suspend fun skipTo(gameId: String, untilStep: Int): AppResult<GameState>
    suspend fun retryGeneration(gameId: String): AppResult<Accepted>

    suspend fun recordPresented(gameId: String, step: StoryStep, stage: Stage)
    suspend fun setStage(gameId: String, stage: Stage)
    suspend fun appendHistory(gameId: String, entry: LogEntry)
    suspend fun markRead(gameId: String, stepId: String)
    suspend fun pending(gameId: String): CachedPending?
    suspend fun savePending(
        requestId: String,
        gameId: String,
        kind: String,
        stepId: String?,
        choiceId: String?,
        text: String?,
        source: String,
    )
    suspend fun clearPending(requestId: String)
    suspend fun clearStoryCache()
}