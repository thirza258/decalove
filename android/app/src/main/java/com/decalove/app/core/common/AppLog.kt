package com.decalove.app.core.common

import android.util.Log
import com.decalove.app.BuildConfig

/**
 * Structured, deliberately narrow logging.
 *
 * Story prose, player names and typed actions are private. They must never reach
 * logcat, crash reports or an analytics SDK, so callers log identifiers and outcomes
 * only: `"batch delivered id=… steps=…"`, never a line of dialogue.
 */
object AppLog {
    private const val MAX_MESSAGE = 220

    fun d(tag: String, message: String) {
        if (BuildConfig.DEBUG) Log.d(safeTag(tag), trim(message))
    }

    fun i(tag: String, message: String) = Log.i(safeTag(tag), trim(message))

    fun w(tag: String, message: String, error: Throwable? = null) {
        Log.w(safeTag(tag), trim(message), error?.takeIf { BuildConfig.DEBUG })
    }

    fun e(tag: String, message: String, error: Throwable? = null) {
        Log.e(safeTag(tag), trim(message), error?.takeIf { BuildConfig.DEBUG })
    }

    private fun trim(message: String): String =
        if (message.length <= MAX_MESSAGE) message else message.take(MAX_MESSAGE) + "…"

    private fun safeTag(tag: String): String =
        tag.take(23).ifBlank { "DecaLove" }
}