package com.decalove.app.domain.model

import com.decalove.app.domain.playback.LogEntry
import com.decalove.app.domain.playback.Stage
import java.time.Instant

data class LibraryGame(
    val gameId: String,
    val worldId: String,
    val worldTitle: String,
    val playerName: String,
    val location: String,
    val arc: String,
    val currentStepIndex: Int,
    val totalSteps: Int,
    val queueDepth: Int,
    val awaitingPlayer: Boolean,
    val ended: Boolean,
    val updatedAt: Instant?,
    val lastPlayedAt: Instant?,
    val lastReadIndex: Int,
    val stage: String,
    val preview: String,
)

data class CachedPending(
    val requestId: String,
    val gameId: String,
    val kind: String,
    val stepId: String?,
    val choiceId: String?,
    val text: String?,
    val source: String,
)

data class CachedPlayback(
    val game: GameState?,
    val lastReadIndex: Int,
    val stage: Stage,
    val steps: List<StoryStep>,
    val history: List<LogEntry>,
    val readStepIds: Set<String>,
    val pending: CachedPending?,
)