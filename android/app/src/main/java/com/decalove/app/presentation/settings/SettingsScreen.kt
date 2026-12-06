package com.decalove.app.presentation.settings

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Surface
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.decalove.app.BuildConfig
import com.decalove.app.domain.model.Route
import com.decalove.app.ui.components.BackRow
import com.decalove.app.ui.components.Eyebrow
import com.decalove.app.ui.components.NetworkPill
import com.decalove.app.ui.components.PrimaryAction
import com.decalove.app.ui.components.SecondaryAction
import com.decalove.app.ui.components.VnBackdrop
import com.decalove.app.ui.components.VnGlassPanel
import com.decalove.app.ui.theme.Vn

@Composable
fun SettingsScreen(
    onBack: () -> Unit,
    onAbout: () -> Unit,
    viewModel: SettingsViewModel = hiltViewModel(),
) {
    val ui by viewModel.ui.collectAsStateWithLifecycle()
    val preferences by viewModel.preferences.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    var confirmClear by remember { mutableStateOf(false) }
    var serverText by rememberSaveable(ui.serverUrl) { mutableStateOf(ui.serverUrl) }

    LaunchedEffect(ui.message) {
        val message = ui.message ?: return@LaunchedEffect
        snackbar.showSnackbar(message)
        viewModel.clearMessage()
    }

    Box(Modifier.fillMaxSize()) {
    VnBackdrop {
        Column(
            Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .statusBarsPadding()
                .navigationBarsPadding()
                .padding(horizontal = 20.dp, vertical = 12.dp),
        ) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                BackRow(onBack = onBack, modifier = Modifier.weight(1f))
                NetworkPill(ui.online)
            }
            Spacer(Modifier.height(18.dp))
            Eyebrow("DecaLove")
            Text(
                "Settings",
                style = MaterialTheme.typography.displayMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            Spacer(Modifier.height(18.dp))

            Section("Server")
            VnGlassPanel(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp)) {
                    Row(
                        Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            if (BuildConfig.ALLOW_SERVER_OVERRIDE) "Story service" else "Production service",
                            style = MaterialTheme.typography.titleMedium,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        Text(
                            if (ui.checkingServer) "Checking…" else if (ui.health != null) "Healthy" else "Unavailable",
                            style = MaterialTheme.typography.labelMedium,
                            color = if (ui.health != null) Vn.Jade else Vn.Danger,
                        )
                    }
                    Spacer(Modifier.height(6.dp))
                    if (BuildConfig.ALLOW_SERVER_OVERRIDE) {
                        OutlinedTextField(
                            value = serverText,
                            onValueChange = { serverText = it },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                            label = { Text("Server URL, including /api/v1/") },
                            supportingText = {
                                Text("Debug builds may use http://10.0.2.2:8000/api/v1/ for an emulator host.")
                            },
                            shape = RoundedCornerShape(10.dp),
                        )
                        Spacer(Modifier.height(8.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            PrimaryAction(
                                "Use server",
                                onClick = { viewModel.setServerUrl(serverText) },
                                modifier = Modifier.weight(1f),
                            )
                            SecondaryAction(
                                "Reset",
                                onClick = viewModel::resetServer,
                                modifier = Modifier.weight(1f),
                            )
                        }
                    } else {
                        Text(
                            ui.serverUrl,
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    ui.health?.let { health ->
                        Spacer(Modifier.height(10.dp))
                        Text(
                            listOfNotNull(
                                health.storage?.let { "storage $it" },
                                health.narrative?.let { "story $it" },
                                health.images?.let { "images $it" },
                            ).joinToString(" · "),
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Spacer(Modifier.height(8.dp))
                    TextButton(onClick = viewModel::checkServer) {
                        Text("Check connection", color = Vn.Gold)
                    }
                }
            }

            Spacer(Modifier.height(18.dp))
            Section("Reading")
            PreferenceSlider(
                label = "Text speed",
                valueLabel = "${preferences.textSpeedCps} cps",
                value = preferences.textSpeedCps.toFloat(),
                range = 10f..120f,
                onChange = { viewModel.setTextSpeed(it.toInt()) },
            )
            PreferenceSwitch("Auto-play", preferences.autoPlay, viewModel::setAutoPlay)
            PreferenceSlider(
                label = "Auto-play pause",
                valueLabel = "${preferences.autoPlayDelayMs / 1000f}s",
                value = preferences.autoPlayDelayMs.toFloat(),
                range = 800f..5000f,
                onChange = { viewModel.setAutoPlayDelay(it.toInt()) },
            )
            PreferenceSlider(
                label = "Text size",
                valueLabel = "${(preferences.fontScale * 100).toInt()}%",
                value = preferences.fontScale,
                range = 0.85f..1.5f,
                onChange = { viewModel.setFontScale(it) },
            )
            PreferenceSlider(
                label = "Dialogue opacity",
                valueLabel = "${(preferences.dialogueOpacity * 100).toInt()}%",
                value = preferences.dialogueOpacity,
                range = 0.4f..0.96f,
                onChange = { viewModel.setDialogueOpacity(it) },
            )

            Spacer(Modifier.height(18.dp))
            Section("Accessibility")
            PreferenceSwitch("High contrast", preferences.highContrast, viewModel::setHighContrast)
            PreferenceSwitch("Reduce motion", preferences.reducedMotion, viewModel::setReducedMotion)
            PreferenceSwitch("Text-only mode", preferences.textOnlyMode, viewModel::setTextOnly)
            PreferenceSwitch("Haptic feedback", preferences.haptics, viewModel::setHaptics)
            PreferenceSwitch("Left-handed controls", preferences.leftHanded, viewModel::setLeftHanded)
            PreferenceSwitch("Skip read dialogue", preferences.skipRead, viewModel::setSkipRead)
            Spacer(Modifier.height(6.dp))
            Text(
                "The app also follows your device's TalkBack and display-size settings. Story text is never rendered as HTML.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            Spacer(Modifier.height(18.dp))
            Section("Story defaults")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                RouteChip(
                    "Single route",
                    preferences.route == Route.SINGLE,
                    Modifier.weight(1f),
                ) { viewModel.setRoute(Route.SINGLE) }
                RouteChip(
                    "Open route",
                    preferences.route == Route.HAREM,
                    Modifier.weight(1f),
                ) { viewModel.setRoute(Route.HAREM) }
            }
            Spacer(Modifier.height(6.dp))
            Text(
                "Language: English (story text). The backend currently writes and returns English prose.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            Spacer(Modifier.height(18.dp))
            Section("Local data")
            VnGlassPanel(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp)) {
                    Text(
                        "Saved pages, reading positions and artwork for offline reading stay on this device. " +
                            "The server remains the source of truth for every story.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Spacer(Modifier.height(10.dp))
                    SecondaryAction(
                        if (ui.clearing) "Clearing…" else "Clear story and image cache",
                        onClick = { confirmClear = true },
                        enabled = !ui.clearing,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }

            Spacer(Modifier.height(18.dp))
            Section("About")
            VnGlassPanel(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp)) {
                    Text(
                        "DecaLove",
                        style = MaterialTheme.typography.titleLarge,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        "Version ${BuildConfig.VERSION_NAME} · ${BuildConfig.BUILD_TYPE}",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Spacer(Modifier.height(8.dp))
                    Text(
                        "A native visual novel client for the DecaLove engine. Stories, relationships and endings " +
                            "are authored and validated by the shared backend; this app only presents them.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Spacer(Modifier.height(10.dp))
                    TextButton(onClick = onAbout) {
                        Text("Credits, privacy and terms", color = Vn.Gold)
                    }
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }

        SnackbarHost(
            hostState = snackbar,
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(16.dp),
        )
    }

    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            containerColor = Vn.Night,
            title = { Text("Clear local cache?") },
            text = {
                Text(
                    "Offline story pages, reading positions and cached art on this device will be removed. " +
                        "Stories on the server are untouched.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    confirmClear = false
                    viewModel.clearCache()
                }) { Text("Clear", color = Vn.Danger) }
            },
            dismissButton = {
                TextButton(onClick = { confirmClear = false }) { Text("Cancel") }
            },
        )
    }
}

@Composable
private fun Section(title: String) {
    Eyebrow(title)
    Spacer(Modifier.height(7.dp))
}

@Composable
private fun PreferenceSwitch(
    label: String,
    checked: Boolean,
    onChange: (Boolean) -> Unit,
) {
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
private fun PreferenceSlider(
    label: String,
    valueLabel: String,
    value: Float,
    range: ClosedFloatingPointRange<Float>,
    onChange: (Float) -> Unit,
) {
    var local by remember(value) { mutableFloatStateOf(value) }
    Column(Modifier.padding(vertical = 4.dp)) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(label, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurface)
            Text(valueLabel, style = MaterialTheme.typography.labelMedium, color = Vn.Mist)
        }
        Slider(
            value = local,
            onValueChange = { local = it },
            valueRange = range,
            onValueChangeFinished = { onChange(local) },
        )
    }
}

@Composable
private fun RouteChip(
    label: String,
    selected: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    Surface(
        onClick = onClick,
        modifier = modifier,
        shape = RoundedCornerShape(12.dp),
        color = if (selected) Vn.Rose.copy(alpha = 0.18f) else Vn.Panel.copy(alpha = 0.55f),
        border = BorderStroke(
            1.dp,
            if (selected) Vn.Rose else MaterialTheme.colorScheme.outline.copy(alpha = 0.45f),
        ),
    ) {
        Text(
            label,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 13.dp),
            style = MaterialTheme.typography.bodyMedium,
            color = if (selected) Vn.Paper else MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}