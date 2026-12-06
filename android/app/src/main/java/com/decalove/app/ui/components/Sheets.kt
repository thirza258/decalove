package com.decalove.app.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.decalove.app.data.preferences.UserPreferences
import com.decalove.app.domain.model.World
import com.decalove.app.domain.playback.LogEntry
import com.decalove.app.domain.playback.LogKind
import com.decalove.app.domain.playback.PlaybackError
import com.decalove.app.ui.theme.Vn

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BacklogSheet(
    history: List<LogEntry>,
    world: World?,
    playerName: String,
    onDismiss: () -> Unit,
) {
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = Vn.Night,
    ) {
        Column(
            Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(bottom = 18.dp),
        ) {
            Text(
                "Story log",
                modifier = Modifier.padding(horizontal = 22.dp, vertical = 10.dp),
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            if (history.isEmpty()) {
                Text(
                    "Nothing has been read yet.",
                    modifier = Modifier.padding(horizontal = 22.dp, vertical = 24.dp),
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            } else {
                LazyColumn(
                    modifier = Modifier
                        .fillMaxWidth()
                        .weight(1f, fill = false)
                        .height(520.dp),
                    contentPadding = androidx.compose.foundation.layout.PaddingValues(
                        start = 22.dp,
                        end = 22.dp,
                        bottom = 18.dp,
                    ),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    items(history, key = { it.id }) { entry ->
                        val speaker = when (entry.kind) {
                            LogKind.PLAYER -> entry.speaker ?: playerName
                            LogKind.DIALOGUE -> world?.character(entry.speaker)?.name
                                ?: entry.speaker?.replaceFirstChar { it.titlecase() }
                            LogKind.NARRATION -> null
                        }
                        val accent = world?.character(entry.speaker)?.palette?.firstOrNull()
                            ?.let { runCatching { Color(android.graphics.Color.parseColor(it)) }.getOrNull() }
                            ?: Vn.Mist
                        Column {
                            if (speaker != null) {
                                Text(
                                    speaker,
                                    style = MaterialTheme.typography.labelMedium,
                                    color = if (entry.kind == LogKind.PLAYER) Vn.Gold else accent,
                                )
                                Spacer(Modifier.height(3.dp))
                            }
                            Text(
                                entry.text,
                                style = MaterialTheme.typography.bodyMedium.copy(
                                    fontStyle = if (entry.kind == LogKind.NARRATION) FontStyle.Italic
                                    else FontStyle.Normal,
                                ),
                                color = if (entry.kind == LogKind.NARRATION)
                                    MaterialTheme.colorScheme.onSurfaceVariant
                                else MaterialTheme.colorScheme.onSurface,
                            )
                        }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FreeTextSheet(
    busy: Boolean,
    contextLabel: String? = null,
    onSubmit: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    var text by rememberSaveable { mutableStateOf("") }
    val focus = remember { FocusRequester() }
    val keyboard = LocalSoftwareKeyboardController.current
    ModalBottomSheet(
        onDismissRequest = { if (!busy) onDismiss() },
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = Vn.Night,
    ) {
        Column(
            Modifier
                .fillMaxWidth()
                .imePadding()
                .navigationBarsPadding()
                .padding(horizontal = 20.dp, vertical = 8.dp),
        ) {
            Text(
                "What do you do?",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            Spacer(Modifier.height(5.dp))
            Text(
                "Say it in your own words. The story decides what actually happens.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (!contextLabel.isNullOrBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(
                    contextLabel,
                    style = MaterialTheme.typography.labelMedium,
                    color = Vn.Gold.copy(alpha = 0.8f),
                )
            }
            Spacer(Modifier.height(14.dp))
            OutlinedTextField(
                value = text,
                onValueChange = { text = it.take(600) },
                modifier = Modifier
                    .fillMaxWidth()
                    .focusRequester(focus),
                minLines = 4,
                maxLines = 8,
                placeholder = {
                    Text("I ask Aiko if she wants to spend the afternoon together.")
                },
                keyboardOptions = KeyboardOptions(
                    capitalization = KeyboardCapitalization.Sentences,
                    imeAction = ImeAction.Default,
                ),
                supportingText = {
                    Text(
                        "${text.length} / 600",
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                },
                shape = RoundedCornerShape(12.dp),
            )
            Spacer(Modifier.height(8.dp))
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.End,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                TextButton(onClick = onDismiss, enabled = !busy) {
                    Text("Cancel", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Spacer(Modifier.width(8.dp))
                PrimaryAction(
                    text = if (busy) "Sending…" else "Send",
                    onClick = {
                        val said = text.trim()
                        if (said.isNotEmpty()) {
                            keyboard?.hide()
                            onSubmit(said)
                        }
                    },
                    enabled = !busy && text.isNotBlank(),
                    modifier = Modifier.width(128.dp),
                )
            }
            Spacer(Modifier.height(10.dp))
        }
    }
    LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ReadingSettingsSheet(
    preferences: UserPreferences,
    onTextSpeed: (Int) -> Unit,
    onAutoPlay: (Boolean) -> Unit,
    onAutoPlayDelay: (Int) -> Unit,
    onFontScale: (Float) -> Unit,
    onOpacity: (Float) -> Unit,
    onHighContrast: (Boolean) -> Unit,
    onReducedMotion: (Boolean) -> Unit,
    onTextOnly: (Boolean) -> Unit,
    onHaptics: (Boolean) -> Unit,
    onLeftHanded: (Boolean) -> Unit,
    onSkipRead: (Boolean) -> Unit,
    onDismiss: () -> Unit,
) {
    var speed by remember(preferences.textSpeedCps) { mutableFloatStateOf(preferences.textSpeedCps.toFloat()) }
    var delay by remember(preferences.autoPlayDelayMs) { mutableFloatStateOf(preferences.autoPlayDelayMs.toFloat()) }
    var font by remember(preferences.fontScale) { mutableFloatStateOf(preferences.fontScale) }
    var opacity by remember(preferences.dialogueOpacity) { mutableFloatStateOf(preferences.dialogueOpacity) }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = Vn.Night,
    ) {
        Column(
            Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(horizontal = 22.dp, vertical = 8.dp),
        ) {
            Text(
                "Reading",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                "These settings only change presentation. The story engine keeps its own state.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(16.dp))
            SettingsSlider(
                label = "Text speed",
                valueLabel = "${speed.toInt()} characters / second",
                value = speed,
                range = 10f..120f,
                onChange = { speed = it },
                onFinished = { onTextSpeed(speed.toInt()) },
            )
            SettingsSwitch("Auto-play", preferences.autoPlay, onAutoPlay)
            SettingsSlider(
                label = "Auto-play pause",
                valueLabel = "${(delay / 1000f)} seconds",
                value = delay,
                range = 800f..5000f,
                onChange = { delay = it },
                onFinished = { onAutoPlayDelay(delay.toInt()) },
            )
            SettingsSlider(
                label = "Text size",
                valueLabel = "${(font * 100).toInt()}%",
                value = font,
                range = 0.85f..1.5f,
                onChange = { font = it },
                onFinished = { onFontScale(font) },
            )
            SettingsSlider(
                label = "Dialogue box opacity",
                valueLabel = "${(opacity * 100).toInt()}%",
                value = opacity,
                range = 0.4f..0.96f,
                onChange = { opacity = it },
                onFinished = { onOpacity(opacity) },
            )
            SettingsSwitch("High contrast", preferences.highContrast, onHighContrast)
            SettingsSwitch("Reduce motion", preferences.reducedMotion, onReducedMotion)
            SettingsSwitch("Text-only mode (hide art)", preferences.textOnlyMode, onTextOnly)
            SettingsSwitch("Haptic feedback", preferences.haptics, onHaptics)
            SettingsSwitch("Left-handed controls", preferences.leftHanded, onLeftHanded)
            SettingsSwitch("Skip read dialogue", preferences.skipRead, onSkipRead)
            Spacer(Modifier.height(10.dp))
        }
    }
}

@Composable
private fun SettingsSwitch(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurface)
        Switch(checked = checked, onCheckedChange = onChange)
    }
}

@Composable
private fun SettingsSlider(
    label: String,
    valueLabel: String,
    value: Float,
    range: ClosedFloatingPointRange<Float>,
    onChange: (Float) -> Unit,
    onFinished: (Float) -> Unit,
) {
    Column(Modifier.padding(vertical = 4.dp)) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(label, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurface)
            Text(valueLabel, style = MaterialTheme.typography.labelMedium, color = Vn.Mist)
        }
        Slider(
            value = value,
            onValueChange = onChange,
            valueRange = range,
            onValueChangeFinished = { onFinished(value) },
        )
    }
}

@Composable
fun PlaybackErrorDialog(
    error: PlaybackError,
    onRetry: () -> Unit,
    onLeave: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = {},
        containerColor = Vn.Night,
        title = {
            Text(
                "The story needs a moment",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
        },
        text = {
            Column {
                Text(
                    error.message,
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(10.dp))
                Text(
                    "Your place is saved. A typed answer stays on this device until it is sent.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = Vn.Mist,
                )
            }
        },
        confirmButton = {
            if (error.retryable) {
                TextButton(
                    onClick = onRetry,
                    colors = ButtonDefaults.textButtonColors(contentColor = Vn.Gold),
                ) { Text("Try again") }
            }
        },
        dismissButton = {
            TextButton(onClick = onLeave) {
                Text("Story library", color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        },
    )
}

@Composable
fun UnsentAnswerCard(
    text: String?,
    onRetry: () -> Unit,
    modifier: Modifier = Modifier,
) {
    VnGlassPanel(modifier.fillMaxWidth()) {
        Column(Modifier.padding(horizontal = 18.dp, vertical = 14.dp)) {
            Eyebrow("Saved answer")
            Spacer(Modifier.height(5.dp))
            Text(
                text?.takeIf { it.isNotBlank() } ?: "Your last answer is waiting to be sent.",
                style = MaterialTheme.typography.bodyLarge.copy(fontStyle = FontStyle.Italic),
                color = MaterialTheme.colorScheme.onSurface,
                maxLines = 3,
                overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
            )
            Spacer(Modifier.height(9.dp))
            Text(
                "It will use the same request, so it can never be applied twice.",
                style = MaterialTheme.typography.labelMedium,
                color = Vn.Mist,
            )
            Spacer(Modifier.height(10.dp))
            PrimaryAction(text = "Send saved answer", onClick = onRetry, modifier = Modifier.width(190.dp))
        }
    }
}