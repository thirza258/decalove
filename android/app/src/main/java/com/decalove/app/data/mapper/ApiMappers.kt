package com.decalove.app.data.mapper

import com.decalove.app.core.network.dto.AcceptedDto
import com.decalove.app.core.network.dto.CharacterStandingDto
import com.decalove.app.core.network.dto.GameStateDto
import com.decalove.app.core.network.dto.RelationshipDeltaDto
import com.decalove.app.core.network.dto.StepsBatchDto
import com.decalove.app.core.network.dto.StoryStepDto
import com.decalove.app.core.network.dto.WorldCharacterDto
import com.decalove.app.core.network.dto.WorldDto
import com.decalove.app.core.network.dto.WorldLocationDto
import com.decalove.app.domain.model.Accepted
import com.decalove.app.domain.model.AssetRef
import com.decalove.app.domain.model.AssetStatus
import com.decalove.app.domain.model.Choice
import com.decalove.app.domain.model.CharacterStanding
import com.decalove.app.domain.model.Delivery
import com.decalove.app.domain.model.DeliveryStatus
import com.decalove.app.domain.model.DialogueLine
import com.decalove.app.domain.model.GameState
import com.decalove.app.domain.model.PendingBatch
import com.decalove.app.domain.model.PlayerProfile
import com.decalove.app.domain.model.RELATIONSHIP_AXES
import com.decalove.app.domain.model.RelationshipDelta
import com.decalove.app.domain.model.Route
import com.decalove.app.domain.model.StepType
import com.decalove.app.domain.model.StoryStep
import com.decalove.app.domain.model.VisualSpec
import com.decalove.app.domain.model.World
import com.decalove.app.domain.model.WorldCharacter
import com.decalove.app.domain.model.WorldContext
import com.decalove.app.domain.model.WorldLocation
import com.decalove.app.domain.model.parseInstant

fun WorldDto.toDomain(): World = World(
    id = id,
    title = title,
    premise = premise,
    tone = tone,
    rating = rating,
    openingLocation = openingLocation,
    characters = characters.map(WorldCharacterDto::toDomain),
    locations = locations.map(WorldLocationDto::toDomain),
    webMode = webMode,
)

private fun WorldCharacterDto.toDomain() = WorldCharacter(
    id = id,
    name = name,
    pronouns = pronouns,
    role = role,
    expressions = expressions,
    palette = palette,
    personality = personality,
    speech = speech,
    likes = likes,
    dislikes = dislikes,
)

private fun WorldLocationDto.toDomain() = WorldLocation(
    id = id,
    name = name,
    description = description,
    palette = palette,
    ambience = ambience,
)

fun GameStateDto.toDomain(): GameState = GameState(
    gameId = gameId,
    worldId = worldId,
    player = PlayerProfile(
        name = player.name,
        pronouns = player.pronouns,
        tone = player.tone,
        romanceFocus = player.romanceFocus,
        route = Route.from(player.route),
    ),
    scene = WorldContext(
        location = world.location,
        timeOfDay = world.timeOfDay,
        weekday = world.weekday,
        day = world.day,
        weather = world.weather,
        presentCharacters = world.presentCharacters,
        arc = world.arc,
        inventory = world.inventory,
    ),
    characters = characters.mapValues { it.value.toDomain() },
    currentStepIndex = currentStepIndex,
    queueDepth = queueDepth,
    awaitingPlayer = awaitingPlayer,
    ended = ended,
    pending = pending?.let { PendingBatch(it.batchId, it.status, it.error) },
    totalSteps = totalSteps,
    updatedAt = parseInstant(updatedAt),
    lastPlayedAt = parseInstant(lastPlayedAt),
)

fun CharacterStandingDto.toDomain() = CharacterStanding(
    id = id,
    name = name.ifBlank { id.replaceFirstChar { it.titlecase() } },
    relationship = relationship,
    currentEmotion = currentEmotion,
    met = met,
    lastSeenStep = lastSeenStep,
)

fun StoryStepDto.toDomain(): StoryStep {
    val spec = visual
    return StoryStep(
        stepId = stepId,
        index = index,
        batchId = batchId,
        type = StepType.from(type),
        location = location.ifBlank { spec?.background.orEmpty() },
        characters = characters,
        narration = narration,
        dialogue = dialogue?.let { DialogueLine(it.speaker, it.text, it.emotion) },
        nextChoices = nextChoices.map { Choice(it.id, it.text) },
        relationshipChanges = relationshipChanges.mapValues { (_, delta) -> delta.toDomain() },
        emotion = emotion,
        visual = spec?.let {
            VisualSpec(
                background = it.background.ifBlank { location },
                character = it.character,
                expression = it.expression,
                pose = it.pose,
                timeOfDay = it.timeOfDay,
                weather = it.weather,
                mood = it.mood,
                composition = it.composition,
            )
        } ?: VisualSpec(location, null, null, null, null, null, null, null),
        backgroundAsset = backgroundAsset?.let {
            AssetRef(it.cacheKey, AssetStatus.from(it.status), it.assetId, it.url)
        },
        characterAsset = characterAsset?.let {
            AssetRef(it.cacheKey, AssetStatus.from(it.status), it.assetId, it.url)
        },
        fallback = fallback,
    )
}

private fun RelationshipDeltaDto.toDomain(): RelationshipDelta {
    val values = mapOf(
        "affection" to affection,
        "trust" to trust,
        "respect" to respect,
        "fear" to fear,
        "jealousy" to jealousy,
        "friendship" to friendship,
        "romance" to romance,
        "familiarity" to familiarity,
        "anger" to anger,
    )
    // Drop zeroes so the UI never flashes an axis that did not move.
    return RelationshipDelta(values.filterValues { it != 0 })
}

fun StepsBatchDto.toDomain() = Delivery(
    status = DeliveryStatus.from(status),
    error = error,
    batchId = batchId,
    steps = steps.map(StoryStepDto::toDomain),
    queueDepth = queueDepth,
    retryAfterMs = retryAfterMs.coerceIn(200, 10_000),
    ambience = ambience,
)

fun AcceptedDto.toDomain() = Accepted(
    gameId = gameId,
    batchId = batchId,
    status = status,
)

fun emptyRelationshipMap(): Map<String, Int> = RELATIONSHIP_AXES.associateWith { 0 }