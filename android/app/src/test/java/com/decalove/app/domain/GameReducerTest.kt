package com.decalove.app.domain

import com.decalove.app.domain.model.CharacterStanding
import com.decalove.app.domain.model.Choice
import com.decalove.app.domain.model.Delivery
import com.decalove.app.domain.model.DeliveryStatus
import com.decalove.app.domain.model.DialogueLine
import com.decalove.app.domain.model.RelationshipDelta
import com.decalove.app.domain.model.StepType
import com.decalove.app.domain.model.StoryStep
import com.decalove.app.domain.model.VisualSpec
import com.decalove.app.domain.playback.GameReducer
import com.decalove.app.domain.playback.GameViewState
import com.decalove.app.domain.playback.LogKind
import com.decalove.app.domain.playback.Phase
import com.decalove.app.domain.playback.PlaybackErrorKind
import com.decalove.app.domain.playback.PlaybackRules
import com.decalove.app.domain.playback.Source
import com.decalove.app.domain.playback.Stage
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class GameReducerTest {
    @Test
    fun `a ready batch presents its first step and buffers the rest`() {
        val state = baseState()
        val next = GameReducer.batchReceived(state, delivery(step(20), step(21), step(22)), true)

        assertEquals("step_20", next.current?.stepId)
        assertEquals(listOf("step_21", "step_22"), next.buffer.map { it.stepId })
        assertEquals(Phase.STORY, next.phase)
        assertEquals(Source.API, next.source)
        assertEquals(22, next.lastReceivedIndex)
        assertFalse(next.busy)
    }

    @Test
    fun `a pending batch shows in-world ambience rather than a spinner`() {
        val state = baseState()
        val next = GameReducer.batchReceived(
            state,
            Delivery(
                status = DeliveryStatus.PENDING,
                error = null,
                batchId = null,
                steps = emptyList(),
                queueDepth = 0,
                retryAfterMs = 900,
                ambience = listOf("Rain taps the window.", "A chair creaks."),
            ),
            true,
        )

        assertEquals(Phase.STORY, next.phase)
        assertTrue(next.waiting)
        assertEquals("Rain taps the window.", next.ambient)
        assertEquals(900, next.retryAfterMs)
        assertEquals(1, next.pendingStreak)
    }

    @Test
    fun `a blocking step puts the player in charge`() {
        val choice = step(
            30,
            type = StepType.CHOICE,
            choices = listOf(Choice("aiko", "Find Aiko."), Choice("ren", "Find Ren.")),
            narration = "The afternoon opens.",
        )
        val next = GameReducer.batchReceived(baseState(), delivery(choice, step(31)), true)

        assertTrue(next.deciding)
        assertEquals(2, next.current?.nextChoices?.size)
        assertTrue(next.current?.isBlocking == true)
    }

    @Test
    fun `answering logs the player and immediately plays the buffered tail`() {
        val choice = step(
            40,
            type = StepType.CHOICE,
            choices = listOf(Choice("a", "Stay.")),
            narration = "What now?",
        )
        val state = GameReducer.batchReceived(baseState(), delivery(choice, step(41), step(42)), true)
        val next = GameReducer.decisionSubmitted(state, "Stay.")

        assertEquals("step_41", next.current?.stepId)
        assertEquals(listOf("step_42"), next.buffer.map { it.stepId })
        assertFalse(next.deciding)
        assertTrue(next.history.any { it.kind == LogKind.PLAYER && it.text == "Stay." })
    }

    @Test
    fun `answering with an empty buffer clears the stale decision and waits`() {
        val choice = step(
            40,
            type = StepType.CHOICE,
            choices = listOf(Choice("a", "Stay.")),
            narration = "What now?",
        )
        val state = GameReducer.batchReceived(baseState(), delivery(choice), true)
        val next = GameReducer.decisionSubmitted(state, "Stay.")

        assertNull(next.current)
        assertTrue(next.waiting)
        assertFalse(next.deciding)
    }

    @Test
    fun `relationship deltas are mirrored once and clamped`() {
        val emotionallyMoving = step(
            50,
            relationshipChanges = mapOf(
                "aiko" to RelationshipDelta(mapOf("affection" to 8, "trust" to -80)),
            ),
            emotion = mapOf("aiko" to "happy"),
        )
        val state = baseState()
        val next = GameReducer.batchReceived(state, delivery(emotionallyMoving), true)
        val aiko = next.standing.getValue("aiko")

        assertEquals(50, aiko.value("affection"))
        assertEquals(0, aiko.value("trust"))
        assertEquals("happy", aiko.currentEmotion)
        assertEquals(1, next.standingSeq)
        assertEquals(8, next.standingDelta.getValue("aiko").get("affection"))

        // Re-presenting the same beat must not move anyone twice.
        val again = GameReducer.batchReceived(next, delivery(emotionallyMoving), true)
        assertEquals(50, again.standing.getValue("aiko").value("affection"))
        assertEquals(1, again.standingSeq)
        assertEquals(1, again.history.count { it.id == emotionallyMoving.stepId })
    }

    @Test
    fun `batch append de-duplicates and updates the received cursor`() {
        val state = GameReducer.batchReceived(baseState(), delivery(step(60), step(61)), true)
        val appended = GameReducer.appendBatch(
            state,
            delivery(step(61), step(62), step(63)),
        )

        assertEquals(63, appended.lastReceivedIndex)
        assertEquals(listOf("61", "62", "63"), appended.buffer.map { it.stepId.removePrefix("step_") })

        val empty = GameReducer.appendBatch(appended, delivery(step(61)))
        assertEquals(appended.buffer, empty.buffer)
    }

    @Test
    fun `awaiting player re-offers the engine's decision without inventing a new one`() {
        val choice = step(
            70,
            type = StepType.CHOICE,
            choices = listOf(Choice("a", "Stay.")),
            narration = "What now?",
        )
        val delivery = Delivery(
            status = DeliveryStatus.AWAITING_PLAYER,
            error = null,
            batchId = null,
            steps = listOf(choice),
            queueDepth = 0,
            retryAfterMs = 700,
            ambience = emptyList(),
        )
        val next = GameReducer.batchReceived(baseState(), delivery, true)
        assertEquals("step_70", next.current?.stepId)
        assertTrue(next.deciding)
    }

    @Test
    fun `ending marks the save complete and stops advancing`() {
        val ending = step(
            80,
            type = StepType.ENDING,
            narration = "The season closes.",
        )
        val state = GameReducer.batchReceived(baseState(), delivery(ending), true)

        assertEquals(Phase.ENDED, state.phase)
        assertTrue(state.ended)
        assertTrue(state.seenEnding)
        assertFalse(state.deciding)
        assertEquals(Stage.ENDED, state.stage)
    }

    @Test
    fun `a failed batch is a retryable generation error`() {
        val failed = Delivery(
            status = DeliveryStatus.FAILED,
            error = "The model is out of reach.",
            batchId = null,
            steps = emptyList(),
            queueDepth = 0,
            retryAfterMs = 700,
            ambience = emptyList(),
        )
        val state = GameReducer.batchReceived(baseState(), failed, true)
        assertEquals(PlaybackErrorKind.GENERATION, state.error?.kind)
        assertEquals("The model is out of reach.", state.error?.message)
        assertTrue(state.error?.retryable == true)
    }

    @Test
    fun `too many pending polls ends the illusion honestly`() {
        var state = baseState()
        val pending = Delivery(
            status = DeliveryStatus.PENDING,
            error = null,
            batchId = null,
            steps = emptyList(),
            queueDepth = 0,
            retryAfterMs = 700,
            ambience = listOf("The room waits."),
        )
        repeat(PlaybackRules.MAX_PENDING_POLLS) {
            state = GameReducer.batchReceived(state, pending, true)
        }
        assertNotNull(state.error)
        assertEquals(PlaybackErrorKind.CONNECTION, state.error?.kind)
        assertFalse(state.waiting)
    }

    @Test
    fun `starting the opening uses local beats and the opening stage`() {
        val steps = listOf(step(0, narration = "First."), step(1, narration = "Second."))
        val state = GameReducer.startOpening(baseState(), steps, Stage.OPENING)
        assertEquals(Source.OPENING, state.source)
        assertEquals(Stage.OPENING, state.stage)
        assertEquals("step_0", state.current?.stepId)
        assertEquals(listOf("step_1"), state.buffer.map { it.stepId })
        assertEquals(1, state.lastReceivedIndex)
    }

    @Test
    fun `history keeps the latest eighty entries`() {
        var state = baseState()
        repeat(90) { index ->
            state = GameReducer.batchReceived(state, delivery(step(100 + index)), true)
        }
        assertEquals(80, state.history.size)
        assertEquals("step_189", state.history.last().id)
        assertEquals("step_110", state.history.first().id)
    }

    private fun baseState(): GameViewState = GameViewState(
        gameId = "game-1",
        phase = Phase.STORY,
        source = Source.API,
        stage = Stage.API,
        standing = mapOf(
            "aiko" to CharacterStanding(
                id = "aiko",
                name = "Aiko Serizawa",
                relationship = mapOf("affection" to 42, "trust" to 80),
                currentEmotion = "composed",
                met = true,
                lastSeenStep = 0,
            ),
        ),
        lastReceivedIndex = -1,
    )

    private fun delivery(vararg steps: StoryStep): Delivery = Delivery(
        status = DeliveryStatus.READY,
        error = null,
        batchId = "batch",
        steps = steps.toList(),
        queueDepth = 0,
        retryAfterMs = 700,
        ambience = emptyList(),
    )

    private fun step(
        index: Int,
        type: StepType = StepType.DIALOGUE,
        choices: List<Choice> = emptyList(),
        narration: String? = null,
        relationshipChanges: Map<String, RelationshipDelta> = emptyMap(),
        emotion: Map<String, String> = emptyMap(),
    ): StoryStep = StoryStep(
        stepId = "step_$index",
        index = index,
        batchId = "batch",
        type = type,
        location = "library",
        characters = emptyList(),
        narration = narration,
        dialogue = if (type == StepType.DIALOGUE) {
            DialogueLine("aiko", "Line $index", null)
        } else {
            null
        },
        nextChoices = choices,
        relationshipChanges = relationshipChanges,
        emotion = emotion,
        visual = VisualSpec("library", null, null, null, null, null, null, null),
        backgroundAsset = null,
        characterAsset = null,
        fallback = false,
    )
}