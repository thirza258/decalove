package com.decalove.app.ui

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.decalove.app.domain.model.Choice
import com.decalove.app.ui.components.ChoiceMenu
import com.decalove.app.ui.components.DialogueBox
import com.decalove.app.ui.theme.DecaLoveTheme
import com.decalove.app.ui.theme.Vn
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class DialogueUiTest {
    @get:Rule
    val compose = createComposeRule()

    @Test
    fun dialogueShowsSpeakerAndText() {
        compose.setContent {
            DecaLoveTheme {
                DialogueBox(
                    speaker = "Aiko Serizawa",
                    speakerColor = Vn.Rose,
                    text = "You must be the transfer.",
                    fullText = "You must be the transfer.",
                    done = true,
                    narration = false,
                    ambient = false,
                    showAdvanceHint = true,
                    dialogueOpacity = 0.8f,
                    fontScale = 1f,
                    reducedMotion = true,
                    highContrast = false,
                )
            }
        }
        compose.onNodeWithText("Aiko Serizawa").assertIsDisplayed()
        compose.onNodeWithText("You must be the transfer.").assertIsDisplayed()
        compose.onNodeWithText("Tap to continue").assertIsDisplayed()
    }

    @Test
    fun choosingAnOptionReportsItsId() {
        var chosen: String? = null
        compose.setContent {
            DecaLoveTheme {
                ChoiceMenu(
                    choices = listOf(
                        Choice("aiko", "Find Aiko."),
                        Choice("ren", "Find Ren."),
                    ),
                    enabled = true,
                    reducedMotion = true,
                    onChoose = { chosen = it },
                    onWriteOwn = {},
                )
            }
        }
        compose.onNodeWithText("Find Aiko.").performClick()
        assertEquals("aiko", chosen)
    }
}