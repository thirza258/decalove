package com.decalove.app.data.cache

import com.decalove.app.core.database.DecaLoveDatabase
import com.decalove.app.core.database.GameSnapshotEntity
import com.decalove.app.core.database.GameSummaryEntity
import com.decalove.app.core.database.HistoryEntryEntity
import com.decalove.app.core.database.PendingSubmissionEntity
import com.decalove.app.core.database.ReadStepEntity
import com.decalove.app.core.database.StoryStepEntity
import com.decalove.app.core.database.WorldCacheEntity
import com.decalove.app.core.network.dto.GameStateDto
import com.decalove.app.core.network.dto.StoryStepDto
import com.decalove.app.core.network.dto.WorldDto
import com.decalove.app.data.mapper.toDomain
import com.decalove.app.domain.model.CachedPending
import com.decalove.app.domain.model.GameState
import com.decalove.app.domain.model.LibraryGame
import com.decalove.app.domain.model.Opening
import com.decalove.app.domain.model.StoryStep
import com.decalove.app.domain.model.World
import com.decalove.app.domain.playback.LogEntry
import com.decalove.app.domain.playback.LogKind
import com.decalove.app.domain.playback.Stage
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.serialization.json.Json
import java.time.Instant
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Local mirror of the server's save. It never becomes the authority: every field either
 * came from the engine or records what this device has already displayed.
 */
@Singleton
class GameCache @Inject constructor(
    database: DecaLoveDatabase,
    private val json: Json,
) {
    private val games = database.games()
    private val steps = database.steps()
    private val history = database.history()
    private val reads = database.readSteps()
    private val snapshots = database.snapshots()
    private val pending = database.pendingSubmissions()
    private val worlds = database.worlds()

    val library: Flow<List<LibraryGame>> = games.observeAll().map { rows -> rows.map(::toLibrary) }

    suspend fun summary(gameId: String): LibraryGame? = games.get(gameId)?.let(::toLibrary)

    suspend fun latestSummary(): LibraryGame? = games.latest()?.let(::toLibrary)

    suspend fun cacheWorld(dto: WorldDto) {
        worlds.upsert(
            WorldCacheEntity(
                id = dto.id,
                payload = json.encodeToString(WorldDto.serializer(), dto),
                cachedAt = System.currentTimeMillis(),
            ),
        )
    }

    suspend fun cachedWorld(): World? = runCatching {
        worlds.latest()?.let { json.decodeFromString(WorldDto.serializer(), it.payload).toDomain() }
    }.getOrNull()

    suspend fun cacheGame(dto: GameStateDto, worldTitle: String?) {
        val existing = games.get(dto.gameId)
        val now = System.currentTimeMillis()
        val stage = when {
            dto.ended -> Stage.ENDED
            existing != null -> runCatching { Stage.valueOf(existing.stage) }.getOrDefault(Stage.OPENING)
            dto.currentStepIndex < 0 -> Stage.OPENING
            dto.currentStepIndex < Opening.CHOICE_STEP -> Stage.OPENING
            dto.currentStepIndex == Opening.CHOICE_STEP -> Stage.OPENING_CHOICE
            dto.currentStepIndex <= Opening.LAST_STEP -> Stage.OPENING_TAIL
            else -> Stage.API
        }
        val lastRead = existing?.lastReadIndex ?: when {
            dto.ended -> dto.currentStepIndex
            dto.currentStepIndex >= Opening.LAST_STEP -> dto.currentStepIndex
            else -> -1
        }
        games.upsert(
            GameSummaryEntity(
                gameId = dto.gameId,
                worldId = dto.worldId,
                worldTitle = worldTitle ?: existing?.worldTitle ?: "DecaLove",
                playerName = dto.player.name.ifBlank { "You" },
                location = dto.world.location,
                arc = dto.world.arc,
                currentStepIndex = dto.currentStepIndex,
                totalSteps = dto.totalSteps,
                queueDepth = dto.queueDepth,
                awaitingPlayer = dto.awaitingPlayer,
                ended = dto.ended,
                updatedAt = dto.updatedAt?.let(::epoch) ?: existing?.updatedAt ?: now,
                lastPlayedAt = dto.lastPlayedAt?.let(::epoch) ?: existing?.lastPlayedAt ?: now,
                lastReadIndex = lastRead,
                stage = stage.name,
                preview = existing?.preview.orEmpty(),
                cachedAt = now,
            ),
        )
        snapshots.upsert(
            GameSnapshotEntity(
                gameId = dto.gameId,
                payload = json.encodeToString(GameStateDto.serializer(), dto),
                savedAt = now,
            ),
        )
    }

    suspend fun snapshot(gameId: String): GameState? = runCatching {
        snapshots.get(gameId)?.let {
            json.decodeFromString(GameStateDto.serializer(), it.payload).toDomain()
        }
    }.getOrNull()

    suspend fun latestSnapshot(): GameState? = runCatching {
        snapshots.latest()?.let {
            json.decodeFromString(GameStateDto.serializer(), it.payload).toDomain()
        }
    }.getOrNull()

    suspend fun cacheSteps(gameId: String, steps: List<StoryStep>) {
        if (steps.isEmpty()) return
        val now = System.currentTimeMillis()
        this.steps.insertAll(
            steps.map {
                StoryStepEntity(
                    gameId = gameId,
                    stepIndex = it.index,
                    stepId = it.stepId,
                    stepJson = json.encodeToString(StoryStepDto.serializer(), it.toDto()),
                    isBlocking = it.isBlocking,
                    cachedAt = now,
                )
            },
        )
    }

    suspend fun stepsAfter(gameId: String, afterIndex: Int): List<StoryStep> =
        steps.after(gameId, afterIndex).mapNotNull(::decodeStep)

    suspend fun allSteps(gameId: String): List<StoryStep> =
        steps.all(gameId).mapNotNull(::decodeStep)

    suspend fun stepAt(gameId: String, index: Int): StoryStep? =
        steps.at(gameId, index)?.let(::decodeStep)

    suspend fun maxCachedIndex(gameId: String): Int = steps.maxIndex(gameId) ?: -1

    suspend fun recordPresented(gameId: String, step: StoryStep, stage: Stage) {
        val now = System.currentTimeMillis()
        val preview = step.displayText.trim().replace('\n', ' ').take(160)
        games.recordPresented(
            gameId = gameId,
            index = step.index,
            stage = stage.name,
            preview = preview,
            playedAt = now,
            now = now,
        )
    }

    suspend fun setStage(gameId: String, stage: Stage) {
        val summary = games.get(gameId) ?: return
        games.upsert(summary.copy(stage = stage.name, cachedAt = System.currentTimeMillis()))
    }

    suspend fun appendHistory(gameId: String, entry: LogEntry) {
        history.insertAll(
            listOf(
                HistoryEntryEntity(
                    gameId = gameId,
                    id = entry.id,
                    kind = entry.kind.name,
                    speaker = entry.speaker,
                    text = entry.text,
                    stepIndex = entry.index,
                ),
            ),
        )
    }

    suspend fun loadHistory(gameId: String): List<LogEntry> =
        history.recent(gameId).map { row ->
            LogEntry(
                id = row.id,
                kind = runCatching { LogKind.valueOf(row.kind) }.getOrDefault(LogKind.NARRATION),
                speaker = row.speaker,
                text = row.text,
                index = row.stepIndex,
            )
        }

    suspend fun markRead(gameId: String, stepId: String) {
        reads.mark(ReadStepEntity(gameId, stepId))
    }

    suspend fun readIds(gameId: String): Set<String> = reads.allFor(gameId).toHashSet()

    suspend fun savePending(
        requestId: String,
        gameId: String,
        kind: String,
        stepId: String?,
        choiceId: String?,
        text: String?,
        source: String,
    ) {
        pending.upsert(
            PendingSubmissionEntity(
                requestId = requestId,
                gameId = gameId,
                kind = kind,
                stepId = stepId,
                choiceId = choiceId,
                text = text,
                source = source,
            ),
        )
    }

    suspend fun pending(gameId: String): CachedPending? = pending.latestFor(gameId)?.let {
        CachedPending(
            requestId = it.requestId,
            gameId = it.gameId,
            kind = it.kind,
            stepId = it.stepId,
            choiceId = it.choiceId,
            text = it.text,
            source = it.source,
        )
    }

    suspend fun clearPending(requestId: String) = pending.delete(requestId)

    suspend fun deleteGame(gameId: String) {
        games.delete(gameId)
    }

    suspend fun clearStoryCache() {
        games.deleteAll()
        worlds.clear()
    }

    suspend fun prune(stepCutoff: Long, historyCutoff: Long) {
        steps.pruneBefore(stepCutoff)
        history.pruneBefore(historyCutoff)
        reads.pruneBefore(historyCutoff)
    }

    private fun decodeStep(entity: StoryStepEntity): StoryStep? = runCatching {
        json.decodeFromString(StoryStepDto.serializer(), entity.stepJson).toDomain()
    }.getOrNull()

    private fun toLibrary(row: GameSummaryEntity) = LibraryGame(
        gameId = row.gameId,
        worldId = row.worldId,
        worldTitle = row.worldTitle,
        playerName = row.playerName,
        location = row.location,
        arc = row.arc,
        currentStepIndex = row.currentStepIndex,
        totalSteps = row.totalSteps,
        queueDepth = row.queueDepth,
        awaitingPlayer = row.awaitingPlayer,
        ended = row.ended,
        updatedAt = row.updatedAt.takeIf { it > 0 }?.let(Instant::ofEpochMilli),
        lastPlayedAt = row.lastPlayedAt.takeIf { it > 0 }?.let(Instant::ofEpochMilli),
        lastReadIndex = row.lastReadIndex,
        stage = row.stage,
        preview = row.preview,
    )

    private fun epoch(iso: String): Long? =
        com.decalove.app.domain.model.parseInstant(iso)?.toEpochMilli()

    private fun StoryStep.toDto(): StoryStepDto = StoryStepDto(
        stepId = stepId,
        index = index,
        batchId = batchId,
        type = type.apiValue,
        location = location,
        characters = characters,
        narration = narration,
        dialogue = dialogue?.let {
            com.decalove.app.core.network.dto.DialogueDto(it.speaker, it.text, it.emotion)
        },
        nextChoices = nextChoices.map {
            com.decalove.app.core.network.dto.ChoiceDto(it.id, it.text)
        },
        relationshipChanges = relationshipChanges.mapValues { (_, delta) ->
            com.decalove.app.core.network.dto.RelationshipDeltaDto(
                affection = delta["affection"],
                trust = delta["trust"],
                respect = delta["respect"],
                fear = delta["fear"],
                jealousy = delta["jealousy"],
                friendship = delta["friendship"],
                romance = delta["romance"],
                familiarity = delta["familiarity"],
                anger = delta["anger"],
            )
        },
        emotion = emotion,
        visual = visual?.let {
            com.decalove.app.core.network.dto.VisualDto(
                background = it.background,
                character = it.character,
                expression = it.expression,
                pose = it.pose,
                timeOfDay = it.timeOfDay,
                weather = it.weather,
                mood = it.mood,
                composition = it.composition,
            )
        },
        backgroundAsset = backgroundAsset?.let {
            com.decalove.app.core.network.dto.AssetRefDto(
                cacheKey = it.cacheKey,
                status = it.status.name.lowercase(),
                assetId = it.assetId,
                url = it.url,
            )
        },
        characterAsset = characterAsset?.let {
            com.decalove.app.core.network.dto.AssetRefDto(
                cacheKey = it.cacheKey,
                status = it.status.name.lowercase(),
                assetId = it.assetId,
                url = it.url,
            )
        },
        fallback = fallback,
    )

    }