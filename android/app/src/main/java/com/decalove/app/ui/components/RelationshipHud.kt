package com.decalove.app.ui.components

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.decalove.app.domain.model.CharacterStanding
import com.decalove.app.domain.model.RelationshipDelta
import com.decalove.app.domain.model.World
import com.decalove.app.domain.model.axisLabel
import com.decalove.app.ui.theme.Vn

@Composable
fun RelationshipHud(
    standing: Map<String, CharacterStanding>,
    delta: Map<String, RelationshipDelta>,
    world: World?,
    compact: Boolean,
    reducedMotion: Boolean,
    modifier: Modifier = Modifier,
) {
    val order = remember(world) { world?.characters?.map { it.id }.orEmpty() }
    val rows = standing.values
        .filter { it.met || delta.containsKey(it.id) }
        .sortedBy { row ->
            val index = order.indexOf(row.id)
            if (index >= 0) index else Int.MAX_VALUE
        }
    if (rows.isEmpty()) return
    var expanded by remember { mutableStateOf(!compact) }

    Column(
        modifier = modifier
            .width(if (compact) 214.dp else 256.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(Color.Black.copy(alpha = 0.42f))
            .padding(horizontal = 12.dp, vertical = 10.dp)
            .animateContentSize(tween(if (reducedMotion) 0 else 260)),
    ) {
        Row(
            Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                "PEOPLE · ${rows.size}",
                style = MaterialTheme.typography.labelMedium,
                color = Color.White.copy(alpha = 0.44f),
                fontSize = 9.sp,
            )
            Text(
                if (expanded) "LESS −" else "MORE +",
                modifier = Modifier
                    .clip(RoundedCornerShape(4.dp))
                    .clickable { expanded = !expanded }
                    .padding(horizontal = 4.dp, vertical = 2.dp),
                style = MaterialTheme.typography.labelMedium,
                color = Vn.Gold.copy(alpha = 0.78f),
                fontSize = 9.sp,
            )
        }
        Spacer(Modifier.size(6.dp))
        Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
            rows.forEach { character ->
                val accent = world?.character(character.id)?.palette?.firstOrNull()
                    ?.let(::safeColor)
                    ?: Vn.RoseSoft
                val moved = delta[character.id]
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        Modifier
                            .size(23.dp)
                            .background(accent, CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(
                            character.name.firstOrNull()?.uppercase() ?: "?",
                            color = Color.Black.copy(alpha = 0.72f),
                            fontSize = 10.sp,
                        )
                    }
                    Spacer(Modifier.width(8.dp))
                    Column(Modifier.weight(1f)) {
                        Row(
                            Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                character.name,
                                style = MaterialTheme.typography.bodyMedium,
                                color = accent,
                                maxLines = 1,
                                fontSize = 12.sp,
                            )
                            Text(
                                "aff ${character.value("affection")}",
                                style = MaterialTheme.typography.labelMedium,
                                color = Color.White.copy(alpha = 0.55f),
                                fontSize = 9.sp,
                            )
                        }
                        Spacer(Modifier.size(4.dp))
                        StatBar(
                            value = character.value("affection"),
                            label = "${character.name}: affection ${character.value("affection")} of 100",
                            color = accent,
                            compact = true,
                        )
                    }
                }
                if (expanded) {
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .padding(start = 31.dp),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        MiniAxis("trust", character.value("trust"), Vn.Jade, Modifier.weight(1f))
                        MiniAxis("romance", character.value("romance"), Vn.RoseSoft, Modifier.weight(1f))
                        MiniAxis("anger", character.value("anger"), Vn.Danger, Modifier.weight(1f))
                    }
                }
                val emotion = character.currentEmotion.takeIf { it != "neutral" }
                if (emotion != null || moved != null) {
                    Row(
                        Modifier.padding(start = 31.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        if (emotion != null) {
                            Text(
                                emotion.replace('_', ' '),
                                style = MaterialTheme.typography.labelMedium.copy(
                                    fontStyle = FontStyle.Italic,
                                ),
                                color = Color.White.copy(alpha = 0.44f),
                                fontSize = 9.sp,
                            )
                        }
                        if (moved != null && !moved.isEmpty) {
                            val positive = moved.values.entries.firstOrNull { it.value != 0 }
                                ?.value?.let { it >= 0 } ?: true
                            Text(
                                moved.summary(),
                                style = MaterialTheme.typography.labelMedium,
                                color = if (positive) Vn.Jade else Vn.Danger,
                                fontSize = 9.sp,
                            )
                        }
                    }
                }
            }
        }
        AnimatedVisibility(
            visible = !expanded && rows.size > 1,
            enter = fadeIn(tween(120)),
            exit = fadeOut(tween(80)),
        ) {
            Text(
                rows.drop(1).joinToString("  ·  ") {
                    "${it.name.substringBefore(' ')} ${it.value("affection")}"
                },
                modifier = Modifier.padding(top = 5.dp),
                style = MaterialTheme.typography.labelMedium,
                color = Color.White.copy(alpha = 0.36f),
                fontSize = 9.sp,
                maxLines = 1,
            )
        }
    }
}

@Composable
private fun MiniAxis(label: String, value: Int, color: Color, modifier: Modifier = Modifier) {
    Column(modifier) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                label,
                color = Color.White.copy(alpha = 0.36f),
                fontSize = 8.sp,
            )
            Text(
                value.toString(),
                color = Color.White.copy(alpha = 0.56f),
                fontSize = 8.sp,
            )
        }
        Spacer(Modifier.size(2.dp))
        StatBar(
            value = value,
            label = "$label $value of 100",
            color = color,
            compact = true,
        )
    }
}

private fun safeColor(raw: String): Color =
    runCatching { Color(android.graphics.Color.parseColor(raw)) }.getOrDefault(Vn.RoseSoft)

@Suppress("unused")
private fun axisSubtitle(axis: String, value: Int): String = "${axisLabel(axis)} $value"