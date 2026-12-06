package com.decalove.app.ui.components

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import kotlinx.coroutines.delay

/**
 * A line of text that reveals itself character by character. A tap while it is running
 * completes it; the same tap on a finished line advances the story. This split is what
 * every visual novel does, and it is why the typewriter lives above the dialogue box.
 */
class TypewriterState internal constructor(
    val fullText: String,
    initiallyDone: Boolean,
    private val textDelayMs: Long,
) {
    var shown by mutableStateOf(if (initiallyDone) fullText else "")
        private set
    var done by mutableStateOf(initiallyDone)
        private set
    private var generation by mutableIntStateOf(0)

    fun complete() {
        if (done) return
        done = true
        shown = fullText
        generation += 1
    }

    internal fun reset() {
        done = false
        shown = ""
        generation += 1
    }

    internal fun show(count: Int) {
        if (!done) shown = fullText.take(count)
    }

    internal fun finish() {
        shown = fullText
        done = true
    }

    internal fun currentGeneration(): Int = generation

    internal val delayMs: Long get() = textDelayMs
}

@Composable
fun rememberTypewriter(
    text: String,
    charactersPerSecond: Int,
    reducedMotion: Boolean,
    key: Any?,
): TypewriterState {
    val immediate = reducedMotion || charactersPerSecond >= 120
    val state = remember(key, text, charactersPerSecond, immediate) {
        TypewriterState(
            fullText = text,
            initiallyDone = immediate,
            textDelayMs = (1_000L / charactersPerSecond.coerceIn(10, 120)).coerceAtLeast(6L),
        )
    }
    LaunchedEffect(state) {
        if (immediate) return@LaunchedEffect
        val generation = state.currentGeneration()
        for (index in 1..text.length) {
            if (state.done || state.currentGeneration() != generation) break
            delay(state.delayMs)
            if (state.done || state.currentGeneration() != generation) break
            state.show(index)
        }
        if (!state.done) state.finish()
    }
    return state
}