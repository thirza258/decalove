package com.decalove.app.presentation.library

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.decalove.app.domain.model.LibraryGame
import com.decalove.app.presentation.home.humanise
import com.decalove.app.presentation.home.relativeTime
import com.decalove.app.ui.components.BackRow
import com.decalove.app.ui.components.EmptyState
import com.decalove.app.ui.components.Eyebrow
import com.decalove.app.ui.components.IconPill
import com.decalove.app.ui.components.LoadingPane
import com.decalove.app.ui.components.NetworkPill
import com.decalove.app.ui.components.PrimaryAction
import com.decalove.app.ui.components.RemoteImage
import com.decalove.app.ui.components.StatBar
import com.decalove.app.ui.components.VnBackdrop
import com.decalove.app.ui.components.VnGlassPanel
import com.decalove.app.ui.components.gradientFor
import com.decalove.app.ui.theme.Vn

@Composable
fun LibraryScreen(
    onBack: () -> Unit,
    onPlay: (String) -> Unit,
    onNewGame: () -> Unit,
    viewModel: LibraryViewModel = hiltViewModel(),
) {
    val ui by viewModel.ui.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    var deleteTarget by remember { mutableStateOf<LibraryGame?>(null) }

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
                    .statusBarsPadding()
                    .navigationBarsPadding()
                    .padding(horizontal = 20.dp, vertical = 12.dp),
            ) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    BackRow(onBack = onBack, modifier = Modifier.weight(1f))
                    NetworkPill(ui.online)
                    Spacer(Modifier.width(6.dp))
                    IconPill(onClick = viewModel::refresh, description = "Refresh library") {
                        Icon(Icons.Outlined.Refresh, null, tint = Vn.Paper)
                    }
                }
                Spacer(Modifier.height(18.dp))
                Eyebrow("Saved to the engine")
                Text(
                    "My stories",
                    style = MaterialTheme.typography.displayMedium,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Spacer(Modifier.height(14.dp))

                when {
                    ui.loading && ui.games.isEmpty() -> LoadingPane("Gathering your stories…")
                    ui.games.isEmpty() -> EmptyState(
                        title = "The shelf is empty",
                        body = "Every story begins with a name and an afternoon. Start one and it will wait here for you.",
                        modifier = Modifier.weight(1f),
                    ) {
                        PrimaryAction("Begin a story", onNewGame)
                    }
                    else -> LazyColumn(
                        modifier = Modifier.weight(1f),
                        contentPadding = PaddingValues(bottom = 20.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        items(ui.games, key = { it.gameId }) { game ->
                            LibraryCard(
                                game = game,
                                candidates = viewModel.coverCandidates(game.location),
                                deleting = ui.deletingId == game.gameId,
                                onOpen = { onPlay(game.gameId) },
                                onDelete = { deleteTarget = game },
                            )
                        }
                    }
                }
            }
        }
        SnackbarHost(
            hostState = snackbar,
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .navigationBarsPadding()
                .padding(16.dp),
        )
    }

    deleteTarget?.let { target ->
        AlertDialog(
            onDismissRequest = { deleteTarget = null },
            containerColor = Vn.Night,
            title = { Text("Remove this story?", color = MaterialTheme.colorScheme.onSurface) },
            text = {
                Text(
                    "${target.worldTitle} — ${target.playerName}. This deletes the save from the story " +
                        "service, including its relationships and memories. It cannot be undone.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        viewModel.delete(target.gameId)
                        deleteTarget = null
                    },
                ) { Text("Remove", color = Vn.Danger) }
            },
            dismissButton = {
                TextButton(onClick = { deleteTarget = null }) {
                    Text("Keep", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            },
        )
    }
}

@Composable
private fun LibraryCard(
    game: LibraryGame,
    candidates: List<String>,
    deleting: Boolean,
    onOpen: () -> Unit,
    onDelete: () -> Unit,
) {
    val total = maxOf(game.totalSteps, game.currentStepIndex + 1, 1)
    val progress = ((game.lastReadIndex + 1).coerceAtLeast(0) * 100 / total).coerceIn(0, 100)
    VnGlassPanel(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(enabled = !deleting, onClick = onOpen),
    ) {
        Row(
            Modifier.padding(12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(13.dp),
        ) {
            Box(
                Modifier
                    .size(width = 66.dp, height = 92.dp)
                    .clip(RoundedCornerShape(10.dp))
                    .background(gradientFor(emptyList())),
            ) {
                RemoteImage(
                    candidates = candidates,
                    contentDescription = null,
                    modifier = Modifier.fillMaxSize(),
                    fallback = {},
                )
                if (game.ended) {
                    Box(
                        Modifier
                            .align(Alignment.BottomStart)
                            .padding(5.dp)
                            .clip(RoundedCornerShape(5.dp))
                            .background(Vn.Ink.copy(alpha = 0.76f))
                            .padding(horizontal = 5.dp, vertical = 2.dp),
                    ) {
                        Text("END", style = MaterialTheme.typography.labelMedium, color = Vn.Gold)
                    }
                }
            }
            Column(Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        game.worldTitle,
                        modifier = Modifier.weight(1f),
                        style = MaterialTheme.typography.titleLarge,
                        color = MaterialTheme.colorScheme.onSurface,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    if (deleting) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(18.dp),
                            strokeWidth = 1.5.dp,
                            color = Vn.Gold,
                        )
                    }
                }
                Spacer(Modifier.height(2.dp))
                Text(
                    "${game.playerName} · ${humanise(game.location)}",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                if (game.preview.isNotBlank()) {
                    Spacer(Modifier.height(3.dp))
                    Text(
                        game.preview,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.72f),
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                Spacer(Modifier.height(8.dp))
                StatBar(
                    value = progress,
                    label = "Story progress $progress percent",
                    color = if (game.ended) Vn.Gold else Vn.RoseSoft,
                )
                Spacer(Modifier.height(5.dp))
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        when {
                            game.ended -> "Complete"
                            game.awaitingPlayer -> "A decision is waiting"
                            else -> "Step ${game.lastReadIndex + 1} of $total"
                        },
                        style = MaterialTheme.typography.labelMedium,
                        color = if (game.ended) Vn.Gold else Vn.Mist,
                    )
                    Text(
                        relativeTime(game.lastPlayedAt),
                        style = MaterialTheme.typography.labelMedium,
                        color = Vn.Mist,
                    )
                }
            }
            IconButton(onClick = onDelete, enabled = !deleting) {
                Icon(
                    Icons.Outlined.DeleteOutline,
                    contentDescription = "Remove ${game.worldTitle}",
                    tint = Color.White.copy(alpha = 0.45f),
                )
            }
        }
    }
}