package com.decalove.app.presentation.newgame

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.decalove.app.domain.model.Route
import com.decalove.app.ui.components.BackRow
import com.decalove.app.ui.components.Eyebrow
import com.decalove.app.ui.components.LoadingPane
import com.decalove.app.ui.components.MenuBackdrop
import com.decalove.app.ui.components.NetworkPill
import com.decalove.app.ui.components.PrimaryAction
import com.decalove.app.ui.components.VnGlassPanel
import com.decalove.app.ui.theme.Vn

private data class ChoiceOption(val value: String, val label: String, val detail: String)

private val TONES = listOf(
    ChoiceOption("warm", "Warm", "Funny, generous. The quiet moments are earned."),
    ChoiceOption("dramatic", "Dramatic", "Sharper. Let things actually go wrong."),
    ChoiceOption("gentle", "Gentle", "Slow. Mostly just people, talking."),
)

private val ROUTES = listOf(
    ChoiceOption("single", "Single route", "Once the year is about someone, it stays about them."),
    ChoiceOption("harem", "Open route", "Nothing has to narrow down. Every bond that is earned is kept."),
)

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun NewGameScreen(
    onBack: () -> Unit,
    onCreated: (String) -> Unit,
    viewModel: NewGameViewModel = hiltViewModel(),
) {
    val ui by viewModel.ui.collectAsStateWithLifecycle()
    val world = ui.world
    val candidates = remember(world) { viewModel.backgroundCandidates() }
    val palette = remember(world) {
        world?.let { it.location(it.openingLocation)?.palette.orEmpty() }.orEmpty()
    }

    LaunchedEffect(ui.createdGameId) {
        val gameId = ui.createdGameId ?: return@LaunchedEffect
        viewModel.consumeCreatedGame()
        onCreated(gameId)
    }

    MenuBackdrop(candidates = candidates, palette = palette) {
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
            Spacer(Modifier.height(22.dp))
            if (ui.loading && world == null) {
                LoadingPane("Opening Class 2-B…")
                return@Column
            }

            Eyebrow("A new year")
            Spacer(Modifier.height(6.dp))
            Text(
                "Who are you?",
                style = MaterialTheme.typography.displayMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            Spacer(Modifier.height(6.dp))
            Text(
                world?.premise?.takeIf { it.isNotBlank() }
                    ?: "Six weeks into the school year, a transfer student walks into Class 2-B.",
                modifier = Modifier.widthIn(max = 620.dp),
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(22.dp))

            VnGlassPanel(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(18.dp)) {
                    OutlinedTextField(
                        value = ui.name,
                        onValueChange = viewModel::setName,
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        label = { Text("What should everyone call you?") },
                        placeholder = { Text("You") },
                        enabled = !ui.busy,
                        keyboardOptions = KeyboardOptions(
                            capitalization = KeyboardCapitalization.Words,
                            imeAction = ImeAction.Done,
                        ),
                        keyboardActions = KeyboardActions(onDone = { viewModel.create() }),
                        supportingText = { Text("${ui.name.length} / 40") },
                        shape = RoundedCornerShape(12.dp),
                    )
                    Spacer(Modifier.height(12.dp))
                    Text(
                        "Pronouns",
                        style = MaterialTheme.typography.labelLarge,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Spacer(Modifier.height(7.dp))
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("they/them", "she/her", "he/him").forEach { pronouns ->
                            SelectablePill(
                                text = pronouns.replace("/", " / "),
                                selected = ui.pronouns == pronouns,
                                enabled = !ui.busy,
                                onClick = { viewModel.setPronouns(pronouns) },
                            )
                        }
                    }
                }
            }

            Spacer(Modifier.height(16.dp))
            Text(
                "What kind of year?",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            Spacer(Modifier.height(9.dp))
            TONES.forEach { tone ->
                SelectableRow(
                    title = tone.label,
                    detail = tone.detail,
                    selected = ui.tone == tone.value,
                    enabled = !ui.busy,
                    onClick = { viewModel.setTone(tone.value) },
                )
                Spacer(Modifier.height(8.dp))
            }

            Spacer(Modifier.height(10.dp))
            Text(
                "Who can the year be about?",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            Spacer(Modifier.height(9.dp))
            ROUTES.forEach { route ->
                SelectableRow(
                    title = route.label,
                    detail = route.detail,
                    selected = ui.route.apiValue == route.value,
                    enabled = !ui.busy,
                    onClick = { viewModel.setRoute(Route.from(route.value)) },
                )
                Spacer(Modifier.height(8.dp))
            }

            if (world != null && world.characters.isNotEmpty()) {
                Spacer(Modifier.height(10.dp))
                Text(
                    "A first pull",
                    style = MaterialTheme.typography.headlineMedium,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    "Optional. Gives the Director a name to lean toward without locking the story.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(8.dp))
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    SelectablePill(
                        text = "Let the story decide",
                        selected = ui.romanceFocus == null,
                        enabled = !ui.busy,
                        onClick = { viewModel.setRomanceFocus(null) },
                    )
                    world.characters.forEach { character ->
                        SelectablePill(
                            text = character.name.substringBefore(' '),
                            selected = ui.romanceFocus == character.id,
                            enabled = !ui.busy,
                            onClick = { viewModel.setRomanceFocus(character.id) },
                        )
                    }
                }
            }

            ui.error?.let { error ->
                Spacer(Modifier.height(16.dp))
                Text(
                    error,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                )
            }

            Spacer(Modifier.height(24.dp))
            PrimaryAction(
                text = if (ui.busy) "Starting…" else "Begin",
                onClick = viewModel::create,
                enabled = !ui.busy && ui.online,
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(8.dp))
            Text(
                "The authored opening plays immediately. The first generated scene is already waiting behind it.",
                style = MaterialTheme.typography.labelMedium,
                color = Color.White.copy(alpha = 0.38f),
            )
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun SelectablePill(
    text: String,
    selected: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    Surface(
        onClick = onClick,
        enabled = enabled,
        shape = RoundedCornerShape(50),
        color = if (selected) Vn.Rose.copy(alpha = 0.22f) else Color.Black.copy(alpha = 0.24f),
        border = BorderStroke(
            1.dp,
            if (selected) Vn.Rose else MaterialTheme.colorScheme.outline.copy(alpha = 0.5f),
        ),
    ) {
        Text(
            text,
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 9.dp),
            style = MaterialTheme.typography.bodyMedium,
            color = if (selected) Vn.Paper else MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun SelectableRow(
    title: String,
    detail: String,
    selected: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    Surface(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(enabled = enabled, onClick = onClick),
        shape = RoundedCornerShape(12.dp),
        color = if (selected) Vn.Rose.copy(alpha = 0.12f) else Vn.Panel.copy(alpha = 0.68f),
        border = BorderStroke(
            1.dp,
            if (selected) Vn.Rose.copy(alpha = 0.8f) else MaterialTheme.colorScheme.outline.copy(alpha = 0.32f),
        ),
    ) {
        Row(
            Modifier.padding(horizontal = 16.dp, vertical = 13.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                Modifier
                    .padding(end = 12.dp)
                    .size(16.dp)
                    .border(
                        1.dp,
                        if (selected) Vn.Rose else Color.White.copy(alpha = 0.24f),
                        CircleShape,
                    )
                    .padding(3.dp),
            ) {
                Box(
                    Modifier
                        .fillMaxSize()
                        .background(
                            if (selected) Vn.Rose else Color.Transparent,
                            CircleShape,
                        ),
                )
            }
            Column {
                Text(
                    title,
                    style = MaterialTheme.typography.titleMedium,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    detail,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    fontSize = 13.sp,
                )
            }
        }
    }
}