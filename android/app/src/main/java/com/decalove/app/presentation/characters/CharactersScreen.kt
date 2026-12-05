package com.decalove.app.presentation.characters

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.decalove.app.domain.model.RELATIONSHIP_AXES
import com.decalove.app.domain.model.WorldCharacter
import com.decalove.app.domain.model.axisLabel
import com.decalove.app.ui.components.BackRow
import com.decalove.app.ui.components.CharacterPortrait
import com.decalove.app.ui.components.Eyebrow
import com.decalove.app.ui.components.LoadingPane
import com.decalove.app.ui.components.NetworkPill
import com.decalove.app.ui.components.StatBar
import com.decalove.app.ui.components.VnBackdrop
import com.decalove.app.ui.theme.Vn

@OptIn(ExperimentalLayoutApi::class, ExperimentalMaterial3Api::class)
@Composable
fun CharactersScreen(
    onBack: () -> Unit,
    viewModel: CharactersViewModel = hiltViewModel(),
) {
    val ui by viewModel.ui.collectAsStateWithLifecycle()
    var selected by remember { mutableStateOf<WorldCharacter?>(null) }

    Box(Modifier.fillMaxSize()) {
        VnBackdrop {
            Column(
                Modifier
                    .fillMaxSize()
                    .statusBarsPadding()
                    .navigationBarsPadding()
                    .padding(horizontal = 20.dp, vertical = 12.dp),
            ) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    BackRow(onBack = onBack, modifier = Modifier.weight(1f))
                    NetworkPill(ui.error == null)
                }
                Spacer(Modifier.height(18.dp))
                Eyebrow(ui.world?.title ?: "The cast")
                Text(
                    "People of Class 2-B",
                    style = MaterialTheme.typography.displayMedium,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Spacer(Modifier.height(5.dp))
                Text(
                    "Everyone has a life the story has not shown you yet. What you see here is what the engine knows.",
                    modifier = Modifier.fillMaxWidth(),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(16.dp))

                when {
                    ui.loading && ui.world == null -> LoadingPane("Opening the cast…")
                    ui.world == null -> Text(
                        ui.error ?: "The cast is unavailable while offline.",
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    else -> LazyVerticalGrid(
                        columns = GridCells.Adaptive(148.dp),
                        modifier = Modifier.weight(1f),
                        contentPadding = PaddingValues(bottom = 20.dp),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        items(ui.world?.characters.orEmpty(), key = { it.id }) { character ->
                            CastCard(
                                character = character,
                                standing = ui.standing(character.id),
                                candidates = viewModel.spriteFor(character.id),
                                onClick = { selected = character },
                            )
                        }
                    }
                }
            }
        }
    }

    selected?.let { character ->
        val standing = ui.standing(character.id)
        ModalBottomSheet(
            onDismissRequest = { selected = null },
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = Vn.Night,
        ) {
            Column(
                Modifier
                    .fillMaxWidth()
                    .navigationBarsPadding()
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 22.dp, vertical = 8.dp),
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                    CharacterPortrait(
                        candidates = listOfNotNull(viewModel.spriteFor(character.id)),
                        name = character.name,
                        palette = character.palette,
                        modifier = Modifier
                            .width(112.dp)
                            .aspectRatio(0.7f),
                    )
                    Column(Modifier.weight(1f)) {
                        Text(
                            character.name,
                            style = MaterialTheme.typography.headlineMedium,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        Spacer(Modifier.height(2.dp))
                        Text(
                            "${character.pronouns} · ${character.role}",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        if (standing != null) {
                            Spacer(Modifier.height(7.dp))
                            Text(
                                standing.currentEmotion.replace('_', ' '),
                                style = MaterialTheme.typography.labelMedium.copy(fontStyle = FontStyle.Italic),
                                color = Vn.Gold,
                            )
                        }
                    }
                }
                Spacer(Modifier.height(18.dp))
                Text(
                    "Personality",
                    style = MaterialTheme.typography.labelLarge,
                    color = Vn.Gold,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    character.personality.ifBlank { character.role },
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                if (character.speech.isNotBlank()) {
                    Spacer(Modifier.height(12.dp))
                    Text("How they speak", style = MaterialTheme.typography.labelLarge, color = Vn.Gold)
                    Spacer(Modifier.height(4.dp))
                    Text(
                        character.speech,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                if (character.likes.isNotEmpty() || character.dislikes.isNotEmpty()) {
                    Spacer(Modifier.height(12.dp))
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        character.likes.forEach { Tag("Likes · $it", Vn.Jade) }
                        character.dislikes.forEach { Tag("Dislikes · $it", Vn.Danger) }
                    }
                }

                Spacer(Modifier.height(18.dp))
                Text(
                    if (standing == null) "Relationships" else "Where you stand",
                    style = MaterialTheme.typography.labelLarge,
                    color = Vn.Gold,
                )
                Spacer(Modifier.height(4.dp))
                if (standing == null) {
                    Text(
                        "Begin or continue a story to see the engine's live values.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else {
                    Spacer(Modifier.height(6.dp))
                    RELATIONSHIP_AXES.forEach { axis ->
                        val value = standing.value(axis)
                        Row(
                            Modifier
                                .fillMaxWidth()
                                .padding(vertical = 4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                axisLabel(axis),
                                modifier = Modifier.width(88.dp),
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            StatBar(
                                value = value,
                                label = "${character.name}: ${axisLabel(axis)} $value of 100",
                                color = axisColor(axis),
                                modifier = Modifier.weight(1f),
                            )
                            Text(
                                "$value",
                                modifier = Modifier.width(34.dp),
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurface,
                                textAlign = androidx.compose.ui.text.style.TextAlign.End,
                            )
                        }
                    }
                }

                Spacer(Modifier.height(16.dp))
                Text(
                    "Expressions",
                    style = MaterialTheme.typography.labelLarge,
                    color = Vn.Gold,
                )
                Spacer(Modifier.height(6.dp))
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    character.expressions.forEach { expression ->
                        Tag(expression.replace('_', ' '), Vn.Mist)
                    }
                }
                Spacer(Modifier.height(24.dp))
            }
        }
    }
}

@Composable
private fun CastCard(
    character: WorldCharacter,
    standing: com.decalove.app.domain.model.CharacterStanding?,
    candidates: String?,
    onClick: () -> Unit,
) {
    val accent = remember(character.palette) {
        character.palette.firstOrNull()
            ?.let { runCatching { Color(android.graphics.Color.parseColor(it)) }.getOrNull() }
            ?: Vn.RoseSoft
    }
    Box(
        Modifier
            .fillMaxWidth()
            .aspectRatio(0.72f)
            .clip(RoundedCornerShape(14.dp))
            .background(Vn.Panel)
            .clickable(onClick = onClick),
    ) {
        CharacterPortrait(
            candidates = listOfNotNull(candidates),
            name = character.name,
            palette = character.palette,
            modifier = Modifier.fillMaxSize(),
        )
        Box(
            Modifier
                .fillMaxSize()
                .background(
                    Brush.verticalGradient(
                        listOf(
                            Color.Transparent,
                            Color.Transparent,
                            Vn.Ink.copy(alpha = 0.92f),
                        ),
                    ),
                ),
        )
        Column(
            Modifier
                .align(Alignment.BottomStart)
                .padding(11.dp),
        ) {
            Text(
                character.name,
                style = MaterialTheme.typography.titleMedium,
                color = Vn.Paper,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                character.role.substringBefore(',').replaceFirstChar { it.titlecase() },
                style = MaterialTheme.typography.labelMedium,
                color = Color.White.copy(alpha = 0.55f),
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                fontSize = 8.sp,
            )
            if (standing != null) {
                Spacer(Modifier.height(4.dp))
                StatBar(
                    value = standing.value("affection"),
                    label = "${character.name}: affection ${standing.value("affection")} of 100",
                    color = accent,
                    compact = true,
                )
            }
        }
    }
}

@Composable
private fun Tag(text: String, color: Color) {
    Surface(
        shape = RoundedCornerShape(50),
        color = color.copy(alpha = 0.10f),
        border = BorderStroke(1.dp, color.copy(alpha = 0.28f)),
    ) {
        Text(
            text,
            modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
            style = MaterialTheme.typography.labelMedium,
            color = color,
            fontSize = 9.sp,
        )
    }
}

private fun axisColor(axis: String): Color = when (axis) {
    "affection", "romance" -> Vn.RoseSoft
    "trust", "friendship" -> Vn.Jade
    "respect", "familiarity" -> Vn.Gold
    "fear", "anger" -> Vn.Danger
    "jealousy" -> Color(0xFFB49AE0)
    else -> Vn.Mist
}