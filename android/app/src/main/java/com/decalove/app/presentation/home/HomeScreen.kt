package com.decalove.app.presentation.home

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoStories
import androidx.compose.material.icons.outlined.FavoriteBorder
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.decalove.app.domain.model.LibraryGame
import com.decalove.app.domain.model.World
import com.decalove.app.ui.components.Eyebrow
import com.decalove.app.ui.components.IconPill
import com.decalove.app.ui.components.LoadingPane
import com.decalove.app.ui.components.MenuBackdrop
import com.decalove.app.ui.components.MenuTile
import com.decalove.app.ui.components.NetworkPill
import com.decalove.app.ui.components.PrimaryAction
import com.decalove.app.ui.components.RemoteImage
import com.decalove.app.ui.components.SecondaryAction
import com.decalove.app.ui.components.StatBar
import com.decalove.app.ui.components.VnGlassPanel
import com.decalove.app.ui.components.gradientFor
import com.decalove.app.ui.theme.Vn
import java.time.Duration
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

@Composable
fun HomeScreen(
    onContinue: (String) -> Unit,
    onNewGame: () -> Unit,
    onLibrary: () -> Unit,
    onCharacters: () -> Unit,
    onSettings: () -> Unit,
    onAbout: () -> Unit,
    viewModel: HomeViewModel = hiltViewModel(),
) {
    val ui by viewModel.ui.collectAsStateWithLifecycle()
    val world = ui.world
    val snackbar = remember { SnackbarHostState() }
    val candidates = remember(world) { viewModel.backgroundCandidates() }
    val palette = remember(world) { world?.let { it.location(it.openingLocation)?.palette.orEmpty() }.orEmpty() }

    LaunchedEffect(ui.message) {
        val message = ui.message ?: return@LaunchedEffect
        snackbar.showSnackbar(message)
        viewModel.clearMessage()
    }

    Box(Modifier.fillMaxSize()) {
        MenuBackdrop(candidates = candidates, palette = palette) {
            if (ui.loading && world == null) {
                LoadingPane("Opening DecaLove…")
            } else {
                Column(
                    Modifier
                        .fillMaxSize()
                        .verticalScroll(rememberScrollState())
                        .statusBarsPadding()
                        .navigationBarsPadding()
                        .padding(horizontal = 20.dp, vertical = 14.dp),
                ) {
                    Row(
                        Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(
                            Modifier
                                .size(34.dp)
                                .clip(CircleShape)
                                .background(Vn.Rose),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                "D",
                                style = MaterialTheme.typography.titleLarge,
                                color = Color(0xFF2A0912),
                            )
                        }
                        Spacer(Modifier.width(10.dp))
                        Text(
                            "DECALOVE",
                            style = MaterialTheme.typography.labelLarge,
                            color = Vn.Paper,
                        )
                        Spacer(Modifier.weight(1f))
                        NetworkPill(ui.online)
                        Spacer(Modifier.width(8.dp))
                        IconPill(onClick = onSettings, description = "Settings") {
                            Icon(Icons.Outlined.Settings, null, tint = Vn.Paper)
                        }
                    }

                    Spacer(Modifier.height(46.dp))
                    Eyebrow(
                        world?.let { "Now showing · ${it.title}" } ?: "An AI-directed visual novel",
                    )
                    Spacer(Modifier.height(8.dp))
                    Text(
                        "DecaLove",
                        style = MaterialTheme.typography.displayLarge,
                        color = Vn.Paper,
                    )
                    Spacer(Modifier.height(8.dp))
                    Text(
                        world?.premise?.takeIf { it.isNotBlank() }
                            ?: "A story written as you read it. Choose, speak, and let the people around you remember.",
                        modifier = Modifier.widthIn(max = 560.dp),
                        style = MaterialTheme.typography.bodyLarge.copy(
                            fontStyle = FontStyle.Italic,
                        ),
                        color = Vn.Paper.copy(alpha = 0.72f),
                    )

                    Spacer(Modifier.height(28.dp))
                    val latest = ui.latestGame
                    if (latest != null && !latest.ended) {
                        HomeContinueCard(
                            game = latest,
                            world = world,
                            candidates = viewModel.locationCandidates(latest.location),
                            onContinue = { onContinue(latest.gameId) },
                        )
                        Spacer(Modifier.height(10.dp))
                        SecondaryAction(
                            text = "Begin a new story",
                            onClick = onNewGame,
                            modifier = Modifier.fillMaxWidth(),
                        )
                    } else {
                        PrimaryAction(
                            text = "Begin a new story",
                            onClick = onNewGame,
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Spacer(Modifier.height(10.dp))
                        SecondaryAction(
                            text = "Open my stories",
                            onClick = onLibrary,
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }

                    Spacer(Modifier.height(22.dp))
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        MenuTile(
                            title = "My stories",
                            subtitle = if (ui.library.isEmpty()) "No saves yet"
                            else "${ui.library.size} saved ${if (ui.library.size == 1) "story" else "stories"}",
                            onClick = onLibrary,
                            modifier = Modifier.weight(1f).heightIn(min = 98.dp),
                        ) {
                            Icon(Icons.Outlined.AutoStories, null, tint = Vn.RoseSoft)
                        }
                        MenuTile(
                            title = "Characters",
                            subtitle = "Meet Class 2-B",
                            onClick = onCharacters,
                            modifier = Modifier.weight(1f).heightIn(min = 98.dp),
                        ) {
                            Icon(Icons.Outlined.FavoriteBorder, null, tint = Vn.Gold)
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        MenuTile(
                            title = "Settings",
                            subtitle = "Reading, motion, server",
                            onClick = onSettings,
                            modifier = Modifier.weight(1f).heightIn(min = 98.dp),
                        ) {
                            Icon(Icons.Outlined.Settings, null, tint = Vn.Jade)
                        }
                        MenuTile(
                            title = "About",
                            subtitle = "Credits and privacy",
                            onClick = onAbout,
                            modifier = Modifier.weight(1f).heightIn(min = 98.dp),
                        ) {
                            Icon(Icons.Outlined.Info, null, tint = Vn.Mist)
                        }
                    }

                    Spacer(Modifier.height(22.dp))
                    Text(
                        "Stories are written and remembered by the DecaLove engine. " +
                            "No provider keys live in this app.",
                        style = MaterialTheme.typography.labelMedium,
                        color = Color.White.copy(alpha = 0.35f),
                    )
                    Spacer(Modifier.height(12.dp))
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
}

@Composable
private fun HomeContinueCard(
    game: LibraryGame,
    world: World?,
    candidates: List<String>,
    onContinue: () -> Unit,
) {
    val location = world?.location(game.location)
    val total = maxOf(game.totalSteps, game.currentStepIndex + 1, 1)
    val progress = ((game.lastReadIndex + 1).coerceAtLeast(0) * 100 / total).coerceIn(0, 100)
    VnGlassPanel(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onContinue),
    ) {
        Row(
            Modifier.padding(14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Box(
                Modifier
                    .size(width = 78.dp, height = 104.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .background(gradientFor(location?.palette.orEmpty())),
            ) {
                RemoteImage(
                    candidates = candidates,
                    contentDescription = null,
                    modifier = Modifier.fillMaxSize(),
                    fallback = {},
                )
            }
            Column(Modifier.weight(1f)) {
                Eyebrow("Continue")
                Spacer(Modifier.height(4.dp))
                Text(
                    game.worldTitle,
                    style = MaterialTheme.typography.titleLarge,
                    color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(3.dp))
                Text(
                    "${game.playerName} · ${location?.name ?: humanise(game.location)}",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(10.dp))
                StatBar(
                    value = progress,
                    label = "Story progress $progress percent",
                    color = Vn.Gold,
                )
                Spacer(Modifier.height(6.dp))
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        "Step ${game.lastReadIndex + 1} of $total",
                        style = MaterialTheme.typography.labelMedium,
                        color = Vn.Mist,
                    )
                    Text(
                        relativeTime(game.lastPlayedAt),
                        style = MaterialTheme.typography.labelMedium,
                        color = Vn.Mist,
                    )
                }
            }
            Icon(
                Icons.Outlined.PlayArrow,
                contentDescription = "Continue ${game.worldTitle}",
                tint = Vn.Gold,
                modifier = Modifier.size(30.dp),
            )
        }
    }
}

internal fun humanise(id: String): String = id
    .split('_')
    .filter { it.isNotBlank() }
    .joinToString(" ") { part -> part.replaceFirstChar { it.titlecase() } }

internal fun relativeTime(instant: Instant?): String {
    if (instant == null) return "Not started"
    val now = Instant.now()
    val duration = Duration.between(instant, now)
    return when {
        duration.isNegative -> "Just now"
        duration.toMinutes() < 1 -> "Just now"
        duration.toHours() < 1 -> "${duration.toMinutes()} min ago"
        duration.toDays() < 1 -> "${duration.toHours()} hr ago"
        duration.toDays() == 1L -> "Yesterday"
        duration.toDays() < 7 -> "${duration.toDays()} days ago"
        else -> DateTimeFormatter.ofPattern("d MMM")
            .withZone(ZoneId.systemDefault())
            .format(instant)
    }
}