package com.decalove.app.domain.playback

import com.decalove.app.domain.model.CharacterStanding
import com.decalove.app.domain.model.GameState
import com.decalove.app.domain.model.PlayerProfile
import com.decalove.app.domain.model.RelationshipDelta
import com.decalove.app.domain.model.StoryStep
import com.decalove.app.domain.model.World
import com.decalove.app.domain.model.WorldContext

enum class Phase { BOOT, INTRO, STORY, ENDED, OFFLINE, EXPIRED }

enum class Source { OPENING, API }

/** What survives a process death, and where playback should pick up. */
enum class Stage { OPENING, OPENING_CHOICE, OPENING_TAIL, API, ENDED }

enum class LogKind { DIALOGUE, NARRATION, PLAYER }

data class LogEntry(
    val id: String,
    val kind: LogKind,
    val speaker: String?,
    val text: String,
    val index: Int,
)

enum class PlaybackErrorKind { GENERATION, CONNECTION, SUBMISSION }

data class PlaybackError(
    val kind: PlaybackErrorKind,
    val message: String,
    val retryable: Boolean = true,
)

data class GameViewState(
    val phase: Phase = Phase.BOOT,
    val introIndex: Int = 0,
    val gameId: String? = null,
    val world: World? = null,
    val player: PlayerProfile? = null,
    val scene: WorldContext? = null,
    val standing: Map<String, CharacterStanding> = emptyMap(),
    val standingDelta: Map<String, RelationshipDelta> = emptyMap(),
    val standingSeq: Int = 0,
    val history: List<LogEntry> = emptyList(),
    val source: Source = Source.OPENING,
    val stage: Stage = Stage.OPENING,
    val buffer: List<StoryStep> = emptyList(),
    val current: StoryStep? = null,
    val deciding: Boolean = false,
    val typing: Boolean = false,
    val busy: Boolean = false,
    val waiting: Boolean = false,
    val ambient: String? = null,
    val ambientIndex: Int = -1,
    val ambientSeen: Int = 0,
    val pendingStreak: Int = 0,
    val offlineStreak: Int = 0,
    val seenEnding: Boolean = false,
    val ended: Boolean = false,
    val error: PlaybackError? = null,
    val message: String? = null,
    val notice: String? = null,
    val retryAfterMs: Int = 700,
    val lastReceivedIndex: Int = -1,
    val readStepIds: Set<String> = emptySet(),
    val networkOnline: Boolean = true,
    val hasUnsentSubmission: Boolean = false,
    val unsentText: String? = null,
) {
    val latestStepIndex: Int
        get() = current?.index ?: maxOf(-1, history.maxOfOrNull { it.index } ?: -1)

    companion object {
        fun fromGame(
            game: GameState,
            world: World?,
            stage: Stage,
            history: List<LogEntry>,
            current: StoryStep?,
            buffer: List<StoryStep>,
            lastReceivedIndex: Int,
            readStepIds: Set<String>,
        ): GameViewState = GameViewState(
            phase = when {
                game.ended -> Phase.ENDED
                current != null -> Phase.STORY
                else -> Phase.BOOT
            },
            gameId = game.gameId,
            world = world,
            player = game.player,
            scene = game.scene,
            standing = game.characters,
            history = history,
            source = if (stage == Stage.OPENING || stage == Stage.OPENING_CHOICE || stage == Stage.OPENING_TAIL) {
                Source.OPENING
            } else {
                Source.API
            },
            stage = stage,
            buffer = buffer,
            current = current,
            deciding = current?.isBlocking == true,
            ended = game.ended,
            lastReceivedIndex = lastReceivedIndex,
            readStepIds = readStepIds,
            waiting = !game.ended && current == null,
        )
    }
}

object PlaybackRules {
    const val BATCH_LIMIT = 20
    const val LONG_POLL_MS = 4_000
    const val HTTP_MARGIN_MS = 5_000
    const val PREFETCH_THRESHOLD = 5
    const val AMBIENT_LIMIT = 6
    const val MAX_PENDING_POLLS = 90
    const val MAX_OFFLINE_STREAK = 3
}

val INTRO_LINES: List<String> = listOf(
    "Six weeks into the school year, a transfer student walks into Class 2-B.",
    "Everyone else has already decided who they are.",
    "You haven't.",
)