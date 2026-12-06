package com.decalove.app.ui.components

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.decalove.app.domain.model.Choice
import com.decalove.app.ui.theme.Vn

@Composable
fun ChoiceMenu(
    choices: List<Choice>,
    enabled: Boolean,
    reducedMotion: Boolean,
    fontScale: Float = 1f,
    onChoose: (String) -> Unit,
    onWriteOwn: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var appeared by remember(choices) { mutableStateOf(false) }
    LaunchedEffect(choices) { appeared = true }
    val visible = appeared

    Column(
        modifier = modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(9.dp),
    ) {
        choices.forEachIndexed { index, choice ->
            AnimatedVisibility(
                visible = visible,
                enter = if (reducedMotion) fadeIn(tween(0)) else
                    fadeIn(tween(320, delayMillis = index * 55)) +
                        slideInVertically(
                            tween(380, delayMillis = index * 55),
                            initialOffsetY = { it / 3 },
                        ),
                exit = fadeOut(tween(100)),
            ) {
                ChoiceRow(
                    index = index + 1,
                    choice = choice,
                    enabled = enabled,
                    fontScale = fontScale,
                    onClick = { onChoose(choice.id) },
                )
            }
        }
        AnimatedVisibility(
            visible = enabled,
            enter = fadeIn(tween(280, delayMillis = choices.size * 55)),
            exit = fadeOut(tween(100)),
        ) {
            Surface(
                onClick = onWriteOwn,
                enabled = enabled,
                shape = RoundedCornerShape(12.dp),
                color = Color.Transparent,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline.copy(alpha = 0.55f)),
                modifier = Modifier
                    .fillMaxWidth()
                    .semantics { role = Role.Button },
            ) {
                Row(
                    Modifier.padding(horizontal = 18.dp, vertical = 13.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Icon(
                        Icons.Outlined.Edit,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.secondary,
                    )
                    Text(
                        "Write what you do instead",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}

@Composable
private fun ChoiceRow(
    index: Int,
    choice: Choice,
    enabled: Boolean,
    fontScale: Float,
    onClick: () -> Unit,
) {
    Surface(
        onClick = onClick,
        enabled = enabled,
        shape = RoundedCornerShape(12.dp),
        color = Vn.Panel.copy(alpha = 0.92f),
        border = BorderStroke(1.dp, Vn.Rose.copy(alpha = 0.24f)),
        modifier = Modifier
            .fillMaxWidth()
            .semantics { role = Role.Button },
    ) {
        Row(
            Modifier.padding(horizontal = 16.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                Modifier
                    .width(3.dp)
                    .height(34.dp)
                    .background(
                        if (index == 1) Vn.Rose else Vn.Gold.copy(alpha = 0.6f),
                        RoundedCornerShape(50),
                    ),
            )
            Spacer(Modifier.width(12.dp))
            Text(
                index.toString().padStart(2, '0'),
                style = MaterialTheme.typography.labelMedium,
                color = Vn.Gold.copy(alpha = 0.78f),
                fontWeight = FontWeight.SemiBold,
                fontSize = 11.sp,
            )
            Spacer(Modifier.width(12.dp))
            Text(
                choice.text,
                style = MaterialTheme.typography.bodyLarge,
                fontSize = (17f * fontScale).sp,
                lineHeight = (24f * fontScale).sp,
                color = MaterialTheme.colorScheme.onSurface,
            )
        }
    }
}