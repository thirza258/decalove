package com.decalove.app.core.network.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class HealthDto(
    val status: String = "",
    val mongodb: Boolean? = null,
    val storage: String? = null,
    val assets: String? = null,
    val narrative: String? = null,
    val images: String? = null,
)

@Serializable
data class WorldDto(
    val id: String,
    val title: String = "DecaLove",
    val premise: String = "",
    val tone: String = "",
    val rating: String = "",
    @SerialName("opening_location") val openingLocation: String = "",
    val characters: List<WorldCharacterDto> = emptyList(),
    val locations: List<WorldLocationDto> = emptyList(),
    @SerialName("web_mode") val webMode: Boolean = false,
)

@Serializable
data class WorldCharacterDto(
    val id: String,
    val name: String = "",
    val pronouns: String = "",
    val role: String = "",
    val expressions: List<String> = emptyList(),
    val palette: List<String> = emptyList(),
    val personality: String = "",
    val speech: String = "",
    val likes: List<String> = emptyList(),
    val dislikes: List<String> = emptyList(),
)

@Serializable
data class WorldLocationDto(
    val id: String,
    val name: String = "",
    val description: String = "",
    val palette: List<String> = emptyList(),
    val ambience: List<String> = emptyList(),
)

@Serializable
data class PlayerDto(
    val name: String = "You",
    val pronouns: String = "they/them",
    val tone: String = "warm",
    @SerialName("romance_focus") val romanceFocus: String? = null,
    val route: String = "single",
)

@Serializable
data class WorldStateDto(
    val location: String = "classroom",
    @SerialName("time_of_day") val timeOfDay: String = "morning",
    val weekday: String = "Monday",
    val day: Int = 1,
    val weather: String = "clear",
    @SerialName("present_characters") val presentCharacters: List<String> = emptyList(),
    val flags: Map<String, kotlinx.serialization.json.JsonElement> = emptyMap(),
    val inventory: List<String> = emptyList(),
    val arc: String = "prologue",
    @SerialName("active_events") val activeEvents: List<String> = emptyList(),
    @SerialName("completed_events") val completedEvents: List<String> = emptyList(),
)

@Serializable
data class CharacterStandingDto(
    val id: String,
    val name: String = "",
    val relationship: Map<String, Int> = emptyMap(),
    @SerialName("current_emotion") val currentEmotion: String = "neutral",
    val met: Boolean = false,
    @SerialName("last_seen_step") val lastSeenStep: Int = -1,
)

@Serializable
data class BatchDto(
    @SerialName("batch_id") val batchId: String = "",
    val status: String = "queued",
    val error: String? = null,
)

@Serializable
data class GameStateDto(
    @SerialName("game_id") val gameId: String,
    @SerialName("world_id") val worldId: String = "",
    val player: PlayerDto = PlayerDto(),
    val world: WorldStateDto = WorldStateDto(),
    val characters: Map<String, CharacterStandingDto> = emptyMap(),
    @SerialName("current_step_index") val currentStepIndex: Int = -1,
    @SerialName("queue_depth") val queueDepth: Int = 0,
    @SerialName("awaiting_player") val awaitingPlayer: Boolean = false,
    val ended: Boolean = false,
    val pending: BatchDto? = null,
    @SerialName("recent_summary") val recentSummary: List<String> = emptyList(),
    @SerialName("total_steps") val totalSteps: Int = 0,
    @SerialName("updated_at") val updatedAt: String? = null,
    @SerialName("last_played_at") val lastPlayedAt: String? = null,
)

@Serializable
data class AssetRefDto(
    @SerialName("cache_key") val cacheKey: String = "",
    val status: String = "unavailable",
    @SerialName("asset_id") val assetId: String? = null,
    val url: String? = null,
)

@Serializable
data class VisualDto(
    val background: String = "",
    val character: String? = null,
    val expression: String? = null,
    val pose: String? = null,
    @SerialName("time_of_day") val timeOfDay: String? = null,
    val weather: String? = null,
    val mood: String? = null,
    val composition: String? = null,
)

@Serializable
data class DialogueDto(
    val speaker: String = "",
    val text: String = "",
    val emotion: String? = null,
)

@Serializable
data class ChoiceDto(
    val id: String,
    val text: String,
)

@Serializable
data class RelationshipDeltaDto(
    val affection: Int = 0,
    val trust: Int = 0,
    val respect: Int = 0,
    val fear: Int = 0,
    val jealousy: Int = 0,
    val friendship: Int = 0,
    val romance: Int = 0,
    val familiarity: Int = 0,
    val anger: Int = 0,
)

@Serializable
data class StoryStepDto(
    @SerialName("step_id") val stepId: String,
    val index: Int = 0,
    @SerialName("batch_id") val batchId: String = "",
    val type: String = "narration",
    val location: String = "",
    val characters: List<String> = emptyList(),
    val narration: String? = null,
    val dialogue: DialogueDto? = null,
    @SerialName("next_choices") val nextChoices: List<ChoiceDto> = emptyList(),
    @SerialName("relationship_changes") val relationshipChanges: Map<String, RelationshipDeltaDto> = emptyMap(),
    val emotion: Map<String, String> = emptyMap(),
    val visual: VisualDto? = null,
    @SerialName("background_asset") val backgroundAsset: AssetRefDto? = null,
    @SerialName("character_asset") val characterAsset: AssetRefDto? = null,
    val fallback: Boolean = false,
)

@Serializable
data class StepsBatchDto(
    val status: String = "pending",
    val error: String? = null,
    @SerialName("batch_id") val batchId: String? = null,
    val steps: List<StoryStepDto> = emptyList(),
    @SerialName("queue_depth") val queueDepth: Int = 0,
    @SerialName("retry_after_ms") val retryAfterMs: Int = 700,
    val ambience: List<String> = emptyList(),
)

@Serializable
data class NextStepDto(
    val status: String = "pending",
    val error: String? = null,
    @SerialName("batch_id") val batchId: String? = null,
    val step: StoryStepDto? = null,
    @SerialName("queue_depth") val queueDepth: Int = 0,
    @SerialName("retry_after_ms") val retryAfterMs: Int = 700,
    val ambience: List<String> = emptyList(),
)

@Serializable
data class AcceptedDto(
    @SerialName("game_id") val gameId: String = "",
    @SerialName("batch_id") val batchId: String? = null,
    val status: String? = null,
)

@Serializable
data class NewGameRequestDto(
    @SerialName("world_id") val worldId: String? = null,
    @SerialName("player_name") val playerName: String = "You",
    val pronouns: String = "they/them",
    val tone: String = "warm",
    @SerialName("romance_focus") val romanceFocus: String? = null,
    val route: String = "single",
)

@Serializable
data class ActionRequestDto(
    val input: String,
    @SerialName("step_id") val stepId: String? = null,
    @SerialName("request_id") val requestId: String? = null,
)

@Serializable
data class ChoiceRequestDto(
    @SerialName("step_id") val stepId: String,
    @SerialName("choice_id") val choiceId: String,
    @SerialName("request_id") val requestId: String? = null,
)

@Serializable
data class SkipRequestDto(
    @SerialName("until_step") val untilStep: Int = 19,
)

@Serializable
data class ApiErrorDto(
    val detail: String? = null,
)