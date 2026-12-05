package com.decalove.app.data.repository

import com.decalove.app.core.common.AppError
import com.decalove.app.core.common.AppLog
import com.decalove.app.core.common.AppResult
import com.decalove.app.core.network.DecaLoveApi
import com.decalove.app.core.network.ServerConfigStore
import com.decalove.app.core.network.dto.ActionRequestDto
import com.decalove.app.core.network.dto.ChoiceRequestDto
import com.decalove.app.core.network.dto.NewGameRequestDto
import com.decalove.app.core.network.dto.SkipRequestDto
import com.decalove.app.data.cache.GameCache
import com.decalove.app.data.mapper.toDomain
import com.decalove.app.di.IoDispatcher
import com.decalove.app.domain.model.Accepted
import com.decalove.app.domain.model.CachedPending
import com.decalove.app.domain.model.CachedPlayback
import com.decalove.app.domain.model.Delivery
import com.decalove.app.domain.model.GameState
import com.decalove.app.domain.model.Health
import com.decalove.app.domain.model.LibraryGame
import com.decalove.app.domain.model.StoryStep
import com.decalove.app.domain.model.World
import com.decalove.app.domain.playback.LogEntry
import com.decalove.app.domain.playback.Stage
import com.decalove.app.domain.repository.NewGameProfile
import com.decalove.app.domain.repository.StoryRepository
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import retrofit2.HttpException
import java.io.IOException
import java.net.SocketTimeoutException
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class StoryRepositoryImpl @Inject constructor(
    private val api: DecaLoveApi,
    private val serverConfig: ServerConfigStore,
    private val cache: GameCache,
    private val json: Json,
    @IoDispatcher private val io: CoroutineDispatcher,
) : StoryRepository {

    override fun observeLibrary(): Flow<List<LibraryGame>> = cache.library

    override suspend fun cachedWorld(): World? = cache.cachedWorld()

    override suspend fun cachedGame(gameId: String): GameState? = cache.snapshot(gameId)

    override suspend fun latestCachedGame(): GameState? = cache.latestSnapshot()

    override suspend fun loadCachedPlayback(gameId: String): CachedPlayback? =
        runCatching {
            val summary = cache.summary(gameId) ?: return@runCatching null
            val stage = runCatching { Stage.valueOf(summary.stage) }.getOrDefault(Stage.OPENING)
            CachedPlayback(
                game = cache.snapshot(gameId),
                lastReadIndex = summary.lastReadIndex,
                stage = stage,
                steps = cache.allSteps(gameId),
                history = cache.loadHistory(gameId),
                readStepIds = cache.readIds(gameId),
                pending = cache.pending(gameId),
            )
        }.getOrElse {
            AppLog.w(TAG, "could not read the local playback cache")
            null
        }

    override suspend fun world(): AppResult<World> = call {
        val dto = api.world()
        cache.cacheWorld(dto)
        dto.toDomain()
    }

    override suspend fun health(): AppResult<Health> = call {
        api.health().let {
            Health(
                status = it.status,
                narrative = it.narrative,
                storage = it.storage,
                assets = it.assets,
                images = it.images,
            )
        }
    }

    override suspend fun createGame(profile: NewGameProfile): AppResult<GameState> = call {
        val worldTitle = cache.cachedWorld()?.title
        val dto = api.createGame(
            NewGameRequestDto(
                playerName = profile.name.ifBlank { "You" },
                pronouns = profile.pronouns,
                tone = profile.tone,
                romanceFocus = profile.romanceFocus,
                route = profile.route.apiValue,
            ),
        )
        runCatching { cache.cacheGame(dto, worldTitle) }
            .onFailure { AppLog.w(TAG, "could not cache a new game") }
        dto.toDomain()
    }

    override suspend fun getGame(gameId: String): AppResult<GameState> = call {
        val worldTitle = cache.cachedWorld()?.title
        val dto = api.game(gameId)
        runCatching { cache.cacheGame(dto, worldTitle) }
            .onFailure { AppLog.w(TAG, "could not cache game state") }
        dto.toDomain()
    }

    override suspend fun refreshLibrary(): AppResult<Unit> {
        val idsResult = call { api.listGames(50) }
        val ids = when (idsResult) {
            is AppResult.Success -> idsResult.data
            is AppResult.Failure -> return idsResult
        }
        if (ids.isEmpty()) return AppResult.Success(Unit)

        val worldTitle = cache.cachedWorld()?.title
        val semaphore = Semaphore(4)
        val firstFailure = java.util.concurrent.atomic.AtomicReference<AppError?>(null)
        val successes = java.util.concurrent.atomic.AtomicInteger(0)
        coroutineScope {
            ids.map { id ->
                async(io) {
                    semaphore.withPermit {
                        try {
                            val dto = api.game(id)
                            runCatching { cache.cacheGame(dto, worldTitle) }
                                .onFailure { AppLog.w(TAG, "could not cache a library entry") }
                            successes.incrementAndGet()
                        } catch (error: CancellationException) {
                            throw error
                        } catch (error: Throwable) {
                            firstFailure.compareAndSet(null, classify(error))
                        }
                    }
                }
            }.awaitAll()
        }
        return if (successes.get() == 0 && firstFailure.get() != null) {
            AppResult.Failure(firstFailure.get()!!)
        } else {
            AppResult.Success(Unit)
        }
    }

    override suspend fun deleteGame(gameId: String): AppResult<Unit> {
        val result = call { api.deleteGame(gameId) }
        return when (result) {
            is AppResult.Success -> {
                cache.deleteGame(gameId)
                AppResult.Success(Unit)
            }
            is AppResult.Failure -> {
                if (result.error is AppError.NotFound) {
                    cache.deleteGame(gameId)
                    AppResult.Success(Unit)
                } else {
                    result
                }
            }
        }
    }

    override suspend fun fetchBatch(
        gameId: String,
        waitMs: Int,
        afterIndex: Int?,
    ): AppResult<Delivery> = call {
        val dto = api.batch(gameId, waitMs = waitMs, afterIndex = afterIndex)
        val delivery = dto.toDomain()
        if (delivery.steps.isNotEmpty()) {
            // Persist before the UI is allowed to show a beat. If the process dies on
            // the next frame, resume can still replay exactly what was delivered. A
            // disk failure must not hide a beat the engine already committed.
            runCatching { cache.cacheSteps(gameId, delivery.steps) }
                .onFailure { AppLog.w(TAG, "could not cache delivered steps") }
        }
        delivery
    }

    override suspend fun submitAction(
        gameId: String,
        text: String,
        stepId: String?,
        requestId: String,
    ): AppResult<Accepted> = call {
        api.action(
            gameId,
            ActionRequestDto(input = text, stepId = stepId, requestId = requestId),
        ).toDomain()
    }

    override suspend fun submitChoice(
        gameId: String,
        stepId: String,
        choiceId: String,
        requestId: String,
    ): AppResult<Accepted> = call {
        api.choice(
            gameId,
            ChoiceRequestDto(stepId = stepId, choiceId = choiceId, requestId = requestId),
        ).toDomain()
    }

    override suspend fun skipTo(gameId: String, untilStep: Int): AppResult<GameState> = call {
        val worldTitle = cache.cachedWorld()?.title
        val dto = api.skip(gameId, SkipRequestDto(untilStep))
        runCatching { cache.cacheGame(dto, worldTitle) }
            .onFailure { AppLog.w(TAG, "could not cache skipped state") }
        dto.toDomain()
    }

    override suspend fun retryGeneration(gameId: String): AppResult<Accepted> = call {
        api.retryGeneration(gameId).toDomain()
    }

    override suspend fun recordPresented(gameId: String, step: StoryStep, stage: Stage) {
        cache.recordPresented(gameId, step, stage)
    }

    override suspend fun setStage(gameId: String, stage: Stage) = cache.setStage(gameId, stage)

    override suspend fun appendHistory(gameId: String, entry: LogEntry) =
        cache.appendHistory(gameId, entry)

    override suspend fun markRead(gameId: String, stepId: String) = cache.markRead(gameId, stepId)

    override suspend fun pending(gameId: String): CachedPending? = cache.pending(gameId)

    override suspend fun savePending(
        requestId: String,
        gameId: String,
        kind: String,
        stepId: String?,
        choiceId: String?,
        text: String?,
        source: String,
    ) = cache.savePending(requestId, gameId, kind, stepId, choiceId, text, source)

    override suspend fun clearPending(requestId: String) = cache.clearPending(requestId)

    override suspend fun clearStoryCache() = cache.clearStoryCache()

    private suspend fun <T> call(block: suspend () -> T): AppResult<T> = withContext(io) {
        try {
            serverConfig.awaitReady()
            AppResult.Success(block())
        } catch (error: CancellationException) {
            throw error
        } catch (error: Throwable) {
            val classified = classify(error)
            if (classified !is AppError.NotFound && classified !is AppError.Conflict) {
                AppLog.w(TAG, "request failed: ${classified.javaClass.simpleName}")
            }
            AppResult.Failure(classified)
        }
    }

    private fun classify(error: Throwable): AppError = when (error) {
        is HttpException -> {
            val code = error.code()
            when (code) {
                401, 403 -> AppError.Unauthorized
                404 -> AppError.NotFound
                409 -> AppError.Conflict
                else -> AppError.Http(code, detail(error))
            }
        }
        is SocketTimeoutException -> AppError.Timeout
        is IOException -> AppError.Network
        is SerializationException -> AppError.Protocol
        else -> AppError.Unexpected(error)
    }

    private fun detail(error: HttpException): String? = runCatching {
        val body = error.response()?.errorBody()?.string()?.take(2_000) ?: return null
        if (body.isBlank()) return null
        json.parseToJsonElement(body).jsonObject["detail"]?.jsonPrimitive?.contentOrNull
    }.getOrNull()

    private companion object {
        const val TAG = "StoryRepository"
    }
}