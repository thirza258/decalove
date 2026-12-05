package com.decalove.app.ui.components

import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.SubcomposeAsyncImage
import coil.request.ImageRequest
import com.decalove.app.core.network.AssetUrlResolver
import com.decalove.app.domain.model.StoryStep
import com.decalove.app.domain.model.World
import com.decalove.app.domain.model.WorldContext
import com.decalove.app.ui.theme.Vn

private val FALLBACK_PALETTE = listOf("#3A4A6B", "#131A2B")

fun gradientFor(palette: List<String>): Brush {
    val colors = when {
        palette.isEmpty() -> FALLBACK_PALETTE
        palette.size == 1 -> listOf(palette[0], palette[0])
        else -> listOf(palette.first(), palette.last())
    }
    return Brush.verticalGradient(colors.map(::parseHex))
}

private fun parseHex(raw: String): Color =
    runCatching { Color(android.graphics.Color.parseColor(raw)) }.getOrDefault(Color(0xFF3A4A6B))

private fun humanise(id: String): String = id
    .split('_', ' ')
    .filter { it.isNotBlank() }
    .joinToString(" ") { part -> part.replaceFirstChar { it.titlecase() } }

/**
 * Coil-backed image with an ordered candidate list. Each failure advances to the next
 * candidate; when the list is exhausted the caller's art-directed fallback stands in.
 * It never blocks the story: a miss is a normal state, not an error screen.
 */
@Composable
fun RemoteImage(
    candidates: List<String>,
    contentDescription: String?,
    modifier: Modifier = Modifier,
    contentScale: ContentScale = ContentScale.Crop,
    crossfade: Boolean = true,
    fallback: @Composable BoxScope.() -> Unit,
) {
    var index by remember(candidates) { mutableIntStateOf(0) }
    val url = candidates.getOrNull(index)
    if (url == null) {
        Box(modifier, content = fallback)
        return
    }
    val context = LocalContext.current
    val request = remember(url, crossfade) {
        ImageRequest.Builder(context)
            .data(url)
            .apply {
                if (crossfade) this.crossfade(320) else this.crossfade(false)
            }
            .build()
    }
    SubcomposeAsyncImage(
        model = request,
        contentDescription = contentDescription,
        modifier = modifier,
        contentScale = contentScale,
        loading = { Box(Modifier.fillMaxSize(), content = fallback) },
        error = { Box(Modifier.fillMaxSize(), content = fallback) },
        onError = {
            if (index < candidates.lastIndex) index += 1 else index = candidates.size
        },
    )
}

private data class BackgroundFrame(
    val location: String,
    val candidates: List<String>,
    val palette: List<String>,
    val name: String,
)

private data class SpriteFrame(
    val character: String,
    val expression: String?,
    val candidates: List<String>,
    val palette: List<String>,
    val name: String,
)

@Composable
fun StageArtwork(
    step: StoryStep?,
    world: World?,
    scene: WorldContext?,
    assets: AssetUrlResolver,
    textOnly: Boolean,
    reducedMotion: Boolean,
    modifier: Modifier = Modifier,
) {
    val locationId = step?.location?.takeIf { it.isNotBlank() }
        ?: step?.visual?.background
        ?: scene?.location
        ?: world?.openingLocation
        ?: ""
    val location = world?.location(locationId)
    val generatedBackground = assets.resolve(step?.backgroundAsset)
    val staticBackground = assets.staticBackgroundCandidates(locationId, scene?.timeOfDay)
    val backgroundCandidates = remember(generatedBackground, staticBackground, textOnly) {
        if (textOnly) emptyList()
        else listOfNotNull(generatedBackground) + staticBackground
    }
    val backgroundFrame = BackgroundFrame(
        location = locationId,
        candidates = backgroundCandidates,
        palette = location?.palette.orEmpty(),
        name = location?.name ?: humanise(locationId),
    )

    val visual = step?.visual
    val characterId = visual?.character
    val character = world?.character(characterId)
    val generatedSprite = assets.resolve(step?.characterAsset)
    val spriteCandidates = remember(generatedSprite, characterId, visual?.expression, textOnly) {
        if (textOnly || characterId == null) emptyList()
        else listOfNotNull(generatedSprite) +
            assets.staticSpriteCandidates(characterId, visual?.expression)
    }
    val spriteFrame = if (characterId == null || textOnly) {
        null
    } else {
        SpriteFrame(
            character = characterId,
            expression = visual?.expression,
            candidates = spriteCandidates,
            palette = character?.palette.orEmpty(),
            name = character?.name ?: humanise(characterId),
        )
    }

    BoxWithConstraints(modifier.fillMaxSize()) {
        val landscape = maxWidth > maxHeight
        val landscapeSpriteWidth = maxWidth * 0.42f
        val portraitSpriteWidth = maxWidth * 0.74f
        val backgroundContent: @Composable (BackgroundFrame) -> Unit = { frame ->
            RemoteImage(
                candidates = frame.candidates,
                contentDescription = null,
                modifier = Modifier.fillMaxSize(),
                contentScale = ContentScale.Crop,
                crossfade = !reducedMotion,
                fallback = {
                    Box(
                        Modifier
                            .fillMaxSize()
                            .background(gradientFor(frame.palette)),
                    ) {
                        Box(
                            Modifier
                                .fillMaxSize()
                                .background(
                                    Brush.verticalGradient(
                                        listOf(Color.Transparent, Color.Black.copy(alpha = 0.55f)),
                                    ),
                                ),
                        )
                        Text(
                            frame.name,
                            modifier = Modifier
                                .align(Alignment.BottomStart)
                                .padding(start = 28.dp, bottom = 34.dp),
                            style = MaterialTheme.typography.headlineMedium,
                            color = Color.White.copy(alpha = 0.74f),
                        )
                    }
                },
            )
        }
        if (reducedMotion) {
            backgroundContent(backgroundFrame)
        } else {
            Crossfade(
                targetState = backgroundFrame,
                animationSpec = tween(650),
                label = "stage-background",
            ) { frame -> backgroundContent(frame) }
        }

        if (spriteFrame != null) {
            val spriteContent: @Composable (SpriteFrame?) -> Unit = { frame ->
                if (frame != null) {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomCenter) {
                        RemoteImage(
                            candidates = frame.candidates,
                            contentDescription = frame.name,
                            modifier = Modifier
                                .fillMaxHeight(if (landscape) 0.92f else 0.72f)
                                .width(if (landscape) landscapeSpriteWidth else portraitSpriteWidth),
                            contentScale = ContentScale.Fit,
                            crossfade = !reducedMotion,
                            fallback = {
                                SpritePlaceholder(
                                    name = frame.name,
                                    expression = frame.expression,
                                    palette = frame.palette,
                                    modifier = Modifier.fillMaxSize(),
                                )
                            },
                        )
                    }
                }
            }
            if (reducedMotion) {
                Box(Modifier.fillMaxSize()) { spriteContent(spriteFrame) }
            } else {
                Crossfade(
                    targetState = spriteFrame,
                    animationSpec = tween(420),
                    label = "stage-sprite",
                ) { frame ->
                    Box(Modifier.fillMaxSize()) { spriteContent(frame) }
                }
            }
        }

        // Readability scrim: the dialogue sits over the bottom third of every scene.
        Box(
            Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .fillMaxHeight(0.46f)
                .background(
                    Brush.verticalGradient(
                        listOf(Color.Transparent, Vn.Ink.copy(alpha = 0.82f)),
                    ),
                ),
        )
    }
}

@Composable
private fun SpritePlaceholder(
    name: String,
    expression: String?,
    palette: List<String>,
    modifier: Modifier = Modifier,
) {
    Box(
        modifier
            .clip(RoundedCornerShape(topStart = 26.dp, topEnd = 26.dp))
            .background(gradientFor(palette)),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            name.trim().firstOrNull()?.uppercase() ?: "?",
            style = MaterialTheme.typography.displayLarge,
            color = Color.White.copy(alpha = 0.18f),
        )
        if (!expression.isNullOrBlank()) {
            Text(
                expression.replace('_', ' '),
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .padding(bottom = 22.dp),
                style = MaterialTheme.typography.labelMedium,
                color = Color.White.copy(alpha = 0.62f),
                textAlign = TextAlign.Center,
            )
        }
    }
}

@Composable
fun MenuBackdrop(
    candidates: List<String>,
    palette: List<String>,
    modifier: Modifier = Modifier,
    content: @Composable BoxScope.() -> Unit,
) {
    Box(modifier.fillMaxSize()) {
        RemoteImage(
            candidates = candidates,
            contentDescription = null,
            modifier = Modifier.fillMaxSize(),
            contentScale = ContentScale.Crop,
            fallback = {
                Box(
                    Modifier
                        .fillMaxSize()
                        .background(gradientFor(palette)),
                )
            },
        )
        Box(
            Modifier
                .fillMaxSize()
                .background(
                    Brush.verticalGradient(
                        listOf(
                            Vn.Ink.copy(alpha = 0.42f),
                            Vn.Ink.copy(alpha = 0.72f),
                            Vn.Ink.copy(alpha = 0.96f),
                        ),
                    ),
                ),
        )
        content()
    }
}

@Composable
fun CharacterPortrait(
    candidates: List<String>,
    name: String,
    palette: List<String>,
    modifier: Modifier = Modifier,
) {
    Box(
        modifier
            .clip(RoundedCornerShape(18.dp))
            .background(gradientFor(palette)),
    ) {
        RemoteImage(
            candidates = candidates,
            contentDescription = name,
            modifier = Modifier.fillMaxSize(),
            contentScale = ContentScale.Crop,
            fallback = {
                Text(
                    name.trim().firstOrNull()?.uppercase() ?: "?",
                    modifier = Modifier.align(Alignment.Center),
                    style = MaterialTheme.typography.displayMedium,
                    color = Color.White.copy(alpha = 0.25f),
                    fontWeight = FontWeight.Medium,
                    maxLines = 1,
                    overflow = TextOverflow.Clip,
                )
            },
        )
    }
}