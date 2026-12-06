package com.decalove.app.domain.playback

import com.decalove.app.domain.model.CharacterStanding
import com.decalove.app.domain.model.Delivery
import com.decalove.app.domain.model.DeliveryStatus
import com.decalove.app.domain.model.GameState
import com.decalove.app.domain.model.RelationshipDelta
import com.decalove.app.domain.model.StoryStep
import com.decalove.app.domain.model.World
import com.decalove.app.domain.model.WorldContext

/**
 * The playback rules, ported from the web client's `machine.ts`, which is itself the
 * port of the Ren'Py `while True` loop. This class has no Android dependencies; the
 * ViewModel supplies network effects around it.
 *
 * Server cursor authority is never assumed here: a delivered batch is simply a list of
 * beats to show. Answering a decision starts an upload; it does not move a local cursor.
 */
object GameReducer {
    private const val HISTORY_LIMIT = 80

    fun withWorld(state: GameViewState, world: World?): GameViewState =
        if (world == null) state else state.copy(world = world)

    fun synced(
        state: GameViewState,
        game: GameState,
    ): GameViewState = state.copy(
        player = game.player,
        scene = game.scene,
        standing = game.characters,
        ended = game.ended,
    )

    fun synced(
        state: GameViewState,
        characters: Map<String, CharacterStanding>?,
        scene: WorldContext?,
    ): GameViewState = state.copy(
        standing = characters ?: state.standing,
        scene = scene ?: state.scene,
    )

    fun finishIntro(state: GameViewState): GameViewState =
        state.copy(phase = Phase.STORY, introIndex = 0)

    fun nextIntro(state: GameViewState): GameViewState {
        val next = state.introIndex + 1
        return if (next >= INTRO_LINES.size) finishIntro(state)
        else state.copy(introIndex = next)
    }

    fun startOpening(
        state: GameViewState,
        steps: List<StoryStep>,
        stage: Stage,
    ): GameViewState {
        val first = steps.firstOrNull() ?: return state.copy(stage = stage)
        return present(
            state.copy(
                phase = Phase.STORY,
                source = Source.OPENING,
                stage = stage,
                error = null,
                busy = false,
                waiting = false,
                lastReceivedIndex = maxOf(
                    state.lastReceivedIndex,
                    steps.maxOfOrNull { it.index } ?: state.lastReceivedIndex,
                ),
            ),
            first,
            steps.drop(1),
        )
    }

    fun present(
        state: GameViewState,
        step: StoryStep,
        rest: List<StoryStep>,
    ): GameViewState {
        val fresh = step.stepId != state.current?.stepId
        val moved = if (fresh) applyStanding(state.standing, step) else emptyMap()
        val changed = moved.isNotEmpty()
        val ending = step.isEnding
        return state.copy(
            phase = if (ending) Phase.ENDED else Phase.STORY,
            standing = if (fresh) standingAfter(state.standing, step) else state.standing,
            standingDelta = when {
                changed -> moved
                fresh -> emptyMap()
                else -> state.standingDelta
            },
            standingSeq = if (changed) state.standingSeq + 1 else state.standingSeq,
            history = if (fresh) appendEntry(state.history, logEntry(step)) else state.history,
            current = step,
            buffer = rest,
            deciding = step.isBlocking,
            typing = false,
            ambient = null,
            ambientSeen = 0,
            waiting = false,
            busy = false,
            error = null,
            seenEnding = state.seenEnding || ending,
            ended = state.ended || ending,
            stage = if (ending) Stage.ENDED else state.stage,
            lastReceivedIndex = maxOf(state.lastReceivedIndex, step.index),
        )
    }

    fun advance(state: GameViewState): GameViewState {
        if (state.buffer.isEmpty()) return state
        val next = state.buffer.first()
        return present(state, next, state.buffer.drop(1))
    }

    fun decisionSubmitted(state: GameViewState, text: String?): GameViewState {
        val said = text?.trim().orEmpty()
        val entry = if (said.isEmpty()) null else LogEntry(
            id = "player:${state.current?.stepId ?: "turn"}:${state.history.size}",
            kind = LogKind.PLAYER,
            speaker = state.player?.name ?: "You",
            text = said,
            index = state.current?.index ?: -1,
        )
        val base = state.copy(
            history = appendEntry(state.history, entry),
            busy = false,
            waiting = true,
            deciding = false,
            typing = false,
            pendingStreak = 0,
            error = null,
        )
        if (base.buffer.isNotEmpty()) {
            val next = base.buffer.first()
            return present(base, next, base.buffer.drop(1))
        }
        return base.copy(current = null, ambient = null)
    }

    fun openingTail(state: GameViewState, steps: List<StoryStep>): GameViewState {
        if (steps.isEmpty()) return state.copy(stage = Stage.API)
        val first = steps.first()
        return present(
            state.copy(
                source = Source.OPENING,
                stage = Stage.OPENING_TAIL,
                waiting = false,
                busy = false,
            ),
            first,
            steps.drop(1),
        )
    }

    fun handoff(state: GameViewState): GameViewState = state.copy(
        source = Source.API,
        stage = Stage.API,
        buffer = emptyList(),
        current = null,
        deciding = false,
        typing = false,
        waiting = true,
        busy = false,
        ambient = null,
        ambientSeen = 0,
        pendingStreak = 0,
        error = null,
    )

    fun batchReceived(
        state: GameViewState,
        delivery: Delivery,
        foreground: Boolean,
    ): GameViewState {
        val settled = state.copy(
            offlineStreak = 0,
            busy = false,
            networkOnline = true,
            lastReceivedIndex = maxOf(
                state.lastReceivedIndex,
                delivery.steps.maxOfOrNull { it.index } ?: state.lastReceivedIndex,
            ),
        )
        return when (delivery.status) {
            DeliveryStatus.FAILED -> settled.copy(
                waiting = false,
                error = PlaybackError(
                    PlaybackErrorKind.GENERATION,
                    delivery.error ?: "The story could not continue. Please try again.",
                ),
            )

            DeliveryStatus.READY -> {
                if (delivery.steps.isEmpty()) {
                    settled.copy(pendingStreak = state.pendingStreak + 1, waiting = true)
                } else {
                    val first = delivery.steps.first()
                    present(
                        settled.copy(
                            pendingStreak = 0,
                            source = Source.API,
                            stage = Stage.API,
                        ),
                        first,
                        delivery.steps.drop(1),
                    )
                }
            }

            DeliveryStatus.AWAITING_PLAYER -> {
                val step = delivery.steps.firstOrNull()
                if (step == null) {
                    settled.copy(pendingStreak = 0, waiting = true)
                } else {
                    present(
                        settled.copy(
                            pendingStreak = 0,
                            source = Source.API,
                            stage = Stage.API,
                        ),
                        step,
                        emptyList(),
                    )
                }
            }

            DeliveryStatus.PENDING -> {
                val streak = state.pendingStreak + 1
                if (streak >= PlaybackRules.MAX_PENDING_POLLS) {
                    settled.copy(
                        waiting = false,
                        error = PlaybackError(
                            PlaybackErrorKind.CONNECTION,
                            "The story is taking too long to answer. Your place is saved.",
                        ),
                    )
                } else {
                    val ambient = nextAmbient(settled, delivery.ambience)
                    settled.copy(
                        waiting = true,
                        pendingStreak = streak,
                        retryAfterMs = delivery.retryAfterMs,
                        ambient = ambient.ambient,
                        ambientIndex = ambient.index,
                        ambientSeen = ambient.seen,
                    )
                }
            }

            DeliveryStatus.ENDED -> {
                val step = delivery.steps.firstOrNull()
                when {
                    step != null && !state.seenEnding -> present(
                        settled.copy(source = Source.API, stage = Stage.ENDED),
                        step,
                        emptyList(),
                    )
                    else -> settled.copy(
                        phase = Phase.ENDED,
                        ended = true,
                        seenEnding = true,
                        stage = Stage.ENDED,
                        deciding = false,
                        waiting = false,
                        ambient = null,
                    )
                }
            }
        }.let { next ->
            // A foreground request that resolved to pending remains "waiting"; nothing
            // else should be marked busy once the response is in hand.
            if (foreground && next.error == null) next.copy(busy = false) else next
        }
    }

    fun appendBatch(state: GameViewState, delivery: Delivery): GameViewState {
        if (delivery.status != DeliveryStatus.READY || delivery.steps.isEmpty()) return state
        val seen = buildSet {
            state.current?.let { add(it.stepId) }
            state.buffer.forEach { add(it.stepId) }
        }
        val fresh = delivery.steps.filter { it.stepId !in seen }
        if (fresh.isEmpty()) return state
        val received = maxOf(state.lastReceivedIndex, fresh.maxOf { it.index })
        if (state.buffer.isEmpty() && (state.current == null || state.waiting) && !state.deciding) {
            return present(
                state.copy(
                    lastReceivedIndex = received,
                    source = Source.API,
                    stage = Stage.API,
                ),
                fresh.first(),
                fresh.drop(1),
            )
        }
        return state.copy(
            buffer = state.buffer + fresh,
            lastReceivedIndex = received,
        )
    }

    fun batchFailed(state: GameViewState, message: String): GameViewState {
        val streak = state.offlineStreak + 1
        return if (streak >= PlaybackRules.MAX_OFFLINE_STREAK) {
            if (state.world?.webMode == true || state.current != null) {
                state.copy(
                    busy = false,
                    waiting = false,
                    offlineStreak = streak,
                    error = PlaybackError(PlaybackErrorKind.CONNECTION, message),
                )
            } else {
                state.copy(
                    busy = false,
                    phase = Phase.OFFLINE,
                    offlineStreak = streak,
                    message = message,
                )
            }
        } else {
            state.copy(
                busy = false,
                waiting = true,
                offlineStreak = streak,
                error = null,
            )
        }
    }

    fun submissionError(state: GameViewState, message: String): GameViewState = state.copy(
        busy = false,
        waiting = false,
        error = PlaybackError(PlaybackErrorKind.SUBMISSION, message),
    )

    fun generationError(state: GameViewState, message: String): GameViewState = state.copy(
        busy = false,
        waiting = false,
        error = PlaybackError(PlaybackErrorKind.GENERATION, message),
    )

    fun retry(state: GameViewState): GameViewState = state.copy(
        error = null,
        busy = true,
        waiting = true,
        offlineStreak = 0,
        pendingStreak = 0,
    )

    fun clearError(state: GameViewState): GameViewState = state.copy(error = null)

    fun typing(state: GameViewState, open: Boolean): GameViewState =
        if (!open || state.deciding) state.copy(typing = open) else state

    fun offline(state: GameViewState, message: String): GameViewState = state.copy(
        phase = Phase.OFFLINE,
        busy = false,
        waiting = false,
        message = message,
    )

    fun expired(state: GameViewState): GameViewState = state.copy(
        phase = Phase.EXPIRED,
        busy = false,
        waiting = false,
    )

    fun markRead(state: GameViewState, stepId: String): GameViewState =
        if (stepId in state.readStepIds) state
        else state.copy(readStepIds = state.readStepIds + stepId)

    fun network(state: GameViewState, online: Boolean): GameViewState =
        state.copy(networkOnline = online)

    fun notice(state: GameViewState, message: String?): GameViewState =
        state.copy(notice = message)

    fun stage(state: GameViewState, stage: Stage): GameViewState = state.copy(stage = stage)

    private fun logEntry(step: StoryStep): LogEntry? {
        val dialogue = step.dialogue
        if (!dialogue?.text.isNullOrBlank()) {
            return LogEntry(
                id = step.stepId,
                kind = LogKind.DIALOGUE,
                speaker = dialogue.speaker,
                text = dialogue.text,
                index = step.index,
            )
        }
        if (!step.narration.isNullOrBlank()) {
            return LogEntry(
                id = step.stepId,
                kind = LogKind.NARRATION,
                speaker = null,
                text = step.narration,
                index = step.index,
            )
        }
        return null
    }

    private fun appendEntry(history: List<LogEntry>, entry: LogEntry?): List<LogEntry> {
        if (entry == null) return history
        if (history.any { it.id == entry.id }) return history
        return (history + entry).takeLast(HISTORY_LIMIT)
    }

    private fun applyStanding(
        standing: Map<String, CharacterStanding>,
        step: StoryStep,
    ): Map<String, RelationshipDelta> {
        val moved = mutableMapOf<String, RelationshipDelta>()
        for ((id, delta) in step.relationshipChanges) {
            val known = standing[id] ?: continue
            val real = delta.values.filter { (axis, amount) ->
                amount != 0 && known.value(axis) + amount != known.value(axis)
            }
            if (real.isNotEmpty()) moved[id] = RelationshipDelta(real)
        }
        return moved
    }

    private fun standingAfter(
        standing: Map<String, CharacterStanding>,
        step: StoryStep,
    ): Map<String, CharacterStanding> {
        val next = standing.toMutableMap()
        for ((id, mood) in step.emotion) {
            next[id]?.let { known -> next[id] = known.copy(currentEmotion = mood) }
        }
        for ((id, delta) in step.relationshipChanges) {
            val known = next[id] ?: continue
            val relationship = known.relationship.toMutableMap()
            for ((axis, amount) in delta.values) {
                if (amount == 0) continue
                val before = relationship[axis] ?: 0
                relationship[axis] = (before + amount).coerceIn(0, 100)
            }
            next[id] = known.copy(relationship = relationship, met = true)
        }
        return next
    }

    private data class Ambient(val ambient: String, val index: Int, val seen: Int)

    private fun nextAmbient(state: GameViewState, ambience: List<String>): Ambient {
        val seen = state.ambientSeen + 1
        if (seen > PlaybackRules.AMBIENT_LIMIT) {
            return Ambient(
                "(The story is still catching up. One moment.)",
                state.ambientIndex,
                seen,
            )
        }
        if (ambience.isEmpty()) {
            return Ambient("The moment holds.", state.ambientIndex, seen)
        }
        val index = (state.ambientIndex + 1) % ambience.size
        return Ambient(ambience[index], index, seen)
    }
}