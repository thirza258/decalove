package com.decalove.app.domain

import com.decalove.app.domain.model.Opening
import com.decalove.app.domain.model.StepType
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The Android opening must stay byte-for-byte aligned with the authored web/Ren'Py
 * opening. The server holds the same beats at indices 0-19, so an off-by-one here
 * would fast-forward over the player's choice or replay an answered turn.
 */
class OpeningTest {
    @Test
    fun `opening has twenty steps ending at the documented indices`() {
        val all = Opening.beforeChoice + Opening.afterChoice
        assertEquals(20, all.size)
        assertEquals((0..19).toList(), all.map { it.index })
        assertEquals("opening_00000", all.first().stepId)
        assertEquals("opening_00019", all.last().stepId)
    }

    @Test
    fun `the only blocking step is the authored choice at fourteen`() {
        val blocking = Opening.beforeChoice.filter { it.isBlocking }
        assertEquals(1, blocking.size)
        assertEquals(Opening.CHOICE_STEP, blocking.single().index)
        assertEquals(StepType.CHOICE, blocking.single().type)
        assertEquals(5, blocking.single().nextChoices.size)
        assertEquals(
            listOf("aiko", "ren", "mika", "haruto", "rooftop"),
            blocking.single().nextChoices.map { it.id },
        )
        assertTrue(Opening.afterChoice.none { it.isBlocking })
    }

    @Test
    fun `the tail stays in the library and the choice is at the boundary`() {
        assertEquals("library", Opening.beforeChoice.last().location)
        assertTrue(Opening.afterChoice.all { it.location == "library" })
        assertEquals(Opening.LAST_STEP, Opening.afterChoice.last().index)
        assertEquals(15, Opening.afterChoice.first().index)
    }
}