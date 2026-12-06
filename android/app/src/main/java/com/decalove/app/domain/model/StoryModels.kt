package com.decalove.app.domain.model

import java.time.Instant
import java.time.OffsetDateTime

val RELATIONSHIP_AXES: List<String> = listOf(
    "affection",
    "trust",
    "respect",
    "fear",
    "jealousy",
    "friendship",
    "romance",
    "familiarity",
    "anger",
)

fun axisLabel(axis: String): String =
    axis.replace('_', ' ').replaceFirstChar { it.titlecase() }

enum class Route(val apiValue: String) {
    SINGLE("single"),
    HAREM("harem");

    companion object {
        fun from(value: String?): Route =
            entries.firstOrNull { it.apiValue == value } ?: SINGLE
    }
}

enum class StepType(val apiValue: String) {
    NARRATION("narration"),
    DIALOGUE("dialogue"),
    TRANSITION("transition"),
    EVENT("event"),
    CHOICE("choice"),
    PROMPT("prompt"),
    ENDING("ending");

    val isBlocking: Boolean get() = this == CHOICE || this == PROMPT
    val isEnding: Boolean get() = this == ENDING

    companion object {
        fun from(value: String?): StepType =
            entries.firstOrNull { it.apiValue == value } ?: NARRATION
    }
}

enum class AssetStatus {
    READY,
    PENDING,
    UNAVAILABLE;

    companion object {
        fun from(value: String?): AssetStatus = when (value) {
            "ready" -> READY
            "pending" -> PENDING
            else -> UNAVAILABLE
        }
    }
}

data class AssetRef(
    val cacheKey: String,
    val status: AssetStatus,
    val assetId: String?,
    val url: String?,
)

data class VisualSpec(
    val background: String,
    val character: String?,
    val expression: String?,
    val pose: String?,
    val timeOfDay: String?,
    val weather: String?,
    val mood: String?,
    val composition: String?,
)

data class DialogueLine(
    val speaker: String,
    val text: String,
    val emotion: String?,
)

data class Choice(
    val id: String,
    val text: String,
)

/** Only the deltas the engine says it applied. Local code never invents one. */
data class RelationshipDelta(
    val values: Map<String, Int>,
) {
    operator fun get(axis: String): Int = values[axis] ?: 0
    val isEmpty: Boolean get() = values.values.none { it != 0 }

    fun summary(limit: Int = 2): String = values.entries
        .filter { it.value != 0 }
        .sortedByDescending { kotlin.math.abs(it.value) }
        .take(limit)
        .joinToString("  ") { (axis, amount) ->
            val sign = if (amount > 0) "+" else "−"
            "$sign${kotlin.math.abs(amount)} ${axisLabel(axis).lowercase()}"
        }
}

data class StoryStep(
    val stepId: String,
    val index: Int,
    val batchId: String,
    val type: StepType,
    val location: String,
    val characters: List<String>,
    val narration: String?,
    val dialogue: DialogueLine?,
    val nextChoices: List<Choice>,
    val relationshipChanges: Map<String, RelationshipDelta>,
    val emotion: Map<String, String>,
    val visual: VisualSpec?,
    val backgroundAsset: AssetRef?,
    val characterAsset: AssetRef?,
    val fallback: Boolean,
) {
    val isBlocking: Boolean get() = type.isBlocking
    val isEnding: Boolean get() = type.isEnding

    val displayText: String
        get() = dialogue?.text?.takeIf { it.isNotBlank() } ?: narration.orEmpty()
}

data class CharacterStanding(
    val id: String,
    val name: String,
    val relationship: Map<String, Int>,
    val currentEmotion: String,
    val met: Boolean,
    val lastSeenStep: Int,
) {
    fun value(axis: String): Int = relationship[axis] ?: 0
}

data class PlayerProfile(
    val name: String,
    val pronouns: String,
    val tone: String,
    val romanceFocus: String?,
    val route: Route,
)

data class WorldContext(
    val location: String,
    val timeOfDay: String,
    val weekday: String,
    val day: Int,
    val weather: String,
    val presentCharacters: List<String>,
    val arc: String,
    val inventory: List<String>,
)

data class WorldCharacter(
    val id: String,
    val name: String,
    val pronouns: String,
    val role: String,
    val expressions: List<String>,
    val palette: List<String>,
    val personality: String,
    val speech: String,
    val likes: List<String>,
    val dislikes: List<String>,
)

data class WorldLocation(
    val id: String,
    val name: String,
    val description: String,
    val palette: List<String>,
    val ambience: List<String>,
)

data class World(
    val id: String,
    val title: String,
    val premise: String,
    val tone: String,
    val rating: String,
    val openingLocation: String,
    val characters: List<WorldCharacter>,
    val locations: List<WorldLocation>,
    val webMode: Boolean,
) {
    fun character(id: String?): WorldCharacter? = characters.firstOrNull { it.id == id }
    fun location(id: String?): WorldLocation? = locations.firstOrNull { it.id == id }
}

data class PendingBatch(
    val batchId: String,
    val status: String,
    val error: String?,
)

data class GameState(
    val gameId: String,
    val worldId: String,
    val player: PlayerProfile,
    val scene: WorldContext,
    val characters: Map<String, CharacterStanding>,
    val currentStepIndex: Int,
    val queueDepth: Int,
    val awaitingPlayer: Boolean,
    val ended: Boolean,
    val pending: PendingBatch?,
    val totalSteps: Int,
    val updatedAt: Instant?,
    val lastPlayedAt: Instant?,
)

enum class DeliveryStatus {
    READY,
    PENDING,
    AWAITING_PLAYER,
    ENDED,
    FAILED;

    companion object {
        fun from(value: String?): DeliveryStatus = when (value) {
            "ready" -> READY
            "awaiting_player" -> AWAITING_PLAYER
            "ended" -> ENDED
            "failed" -> FAILED
            else -> PENDING
        }
    }
}

data class Delivery(
    val status: DeliveryStatus,
    val error: String?,
    val batchId: String?,
    val steps: List<StoryStep>,
    val queueDepth: Int,
    val retryAfterMs: Int,
    val ambience: List<String>,
)

data class Accepted(
    val gameId: String,
    val batchId: String?,
    val status: String?,
)

data class Health(
    val status: String,
    val narrative: String?,
    val storage: String?,
    val assets: String?,
    val images: String?,
)

fun parseInstant(value: String?): Instant? {
    if (value.isNullOrBlank()) return null
    return runCatching { Instant.parse(value) }
        .recoverCatching { OffsetDateTime.parse(value).toInstant() }
        .getOrNull()
}