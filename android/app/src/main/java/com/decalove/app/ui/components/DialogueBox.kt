package com.decalove.app.ui.components

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.decalove.app.ui.theme.Vn

@Composable
fun DialogueBox(
    speaker: String?,
    speakerColor: Color,
    text: String,
    fullText: String,
    done: Boolean,
    narration: Boolean,
    ambient: Boolean,
    showAdvanceHint: Boolean,
    dialogueOpacity: Float,
    fontScale: Float,
    reducedMotion: Boolean,
    highContrast: Boolean,
    modifier: Modifier = Modifier,
) {
    val bodySize = (19f * fontScale).sp
    val bodyLine = (29f * fontScale).sp
    val alpha = if (highContrast) 0.97f else dialogueOpacity.coerceIn(0.4f, 0.96f)
    Column(modifier.fillMaxWidth()) {
        if (!speaker.isNullOrBlank()) {
            Row(
                modifier = Modifier
                    .padding(start = 16.dp)
                    .clip(RoundedCornerShape(topStart = 10.dp, topEnd = 10.dp))
                    .background(Vn.Ink.copy(alpha = (alpha + 0.08f).coerceAtMost(1f)))
                    .border(
                        1.dp,
                        speakerColor.copy(alpha = 0.55f),
                        RoundedCornerShape(topStart = 10.dp, topEnd = 10.dp),
                    )
                    .padding(horizontal = 16.dp, vertical = 7.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Box(
                    Modifier
                        .width(18.dp)
                        .height(2.dp)
                        .background(speakerColor),
                )
                Text(
                    speaker,
                    style = MaterialTheme.typography.titleMedium,
                    color = if (highContrast) Color.White else speakerColor,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
        Box(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(16.dp))
                .background(Vn.Ink.copy(alpha = alpha))
                .border(
                    1.dp,
                    if (highContrast) Color.White.copy(alpha = 0.6f)
                    else Color.White.copy(alpha = 0.12f),
                    RoundedCornerShape(16.dp),
                )
                .padding(horizontal = 22.dp, vertical = 20.dp)
                .semantics(mergeDescendants = true) {
                    contentDescription = buildString {
                        if (!speaker.isNullOrBlank()) append("$speaker. ")
                        append(fullText)
                    }
                },
        ) {
            Column {
                Text(
                    text = if (text.isEmpty() && !done) " " else text,
                    style = MaterialTheme.typography.bodyLarge.copy(
                        fontSize = bodySize,
                        lineHeight = bodyLine,
                        fontStyle = if (narration || ambient) FontStyle.Italic else FontStyle.Normal,
                        color = when {
                            highContrast -> Color.White
                            ambient -> Vn.Mist
                            narration -> Vn.Paper.copy(alpha = 0.92f)
                            else -> MaterialTheme.colorScheme.onSurface
                        },
                    ),
                )
                Spacer(Modifier.height(8.dp))
                Row(
                    Modifier
                        .fillMaxWidth()
                        .height(16.dp),
                    horizontalArrangement = Arrangement.End,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    AnimatedVisibility(
                        visible = showAdvanceHint,
                        enter = fadeIn(tween(180)),
                        exit = fadeOut(tween(120)),
                    ) {
                        AdvanceHint(reducedMotion)
                    }
                }
            }
        }
    }
}

@Composable
private fun AdvanceHint(reducedMotion: Boolean) {
    val transition = rememberInfiniteTransition(label = "advance")
    val offset by transition.animateFloat(
        initialValue = 0f,
        targetValue = if (reducedMotion) 0f else 3f,
        animationSpec = infiniteRepeatable(
            animation = tween(850),
            repeatMode = RepeatMode.Reverse,
        ),
        label = "advance-offset",
    )
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(
            "Tap to continue",
            style = MaterialTheme.typography.labelMedium,
            color = Vn.Gold.copy(alpha = 0.78f),
            fontSize = 10.sp,
        )
        Spacer(Modifier.width(7.dp))
        Text(
            "▾",
            modifier = Modifier.graphicsLayer { translationY = offset },
            color = Vn.Gold.copy(alpha = 0.82f),
            fontSize = 12.sp,
            textAlign = TextAlign.End,
        )
    }
}