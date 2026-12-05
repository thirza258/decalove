package com.decalove.app.presentation.game

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoStories
import androidx.compose.material.icons.outlined.FavoriteBorder
import androidx.compose.material.icons.outlined.Home
import androidx.compose.material.icons.outlined.KeyboardAlt
import androidx.compose.material.icons.outlined.MenuBook
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.decalove.app.domain.model.CharacterStanding
import com.decalove.app.domain.model.StepType
import com.decalove.app.domain.playback.GameViewState
import com.decalove.app.domain.playback.Phase
import com.decalove.app.domain.playback.PlaybackRules
import com.decalove.app.domain.playback.Source
import com.decalove.app.ui.components.BacklogSheet
import com.decalove.app.ui.components.ChoiceMenu
import com.decalove.app.ui.components.DialogueBox
import com.decalove.app.ui.components.FreeTextSheet
import com.decalove.app.ui.components.IconPill
import com.decalove.app.ui.components.MenuBackdrop
import com.decalove.app.ui.components.PlaybackErrorDialog
import com.decalove.app.ui.components.PrimaryAction
import com.decalove.app.ui.components.ReadingSettingsSheet
import com.decalove.app.ui.components.RelationshipHud
import com.decalove.app.ui.components.RemoteImage
import com.decalove.app.ui.components.SecondaryAction
import com.decalove.app.ui.components.StageArtwork
import com.decalove.app.ui.components.UnsentAnswerCard
import com.decalove.app.ui.components.VnGlassPanel
import com.decalove.app.ui.components.rememberTypewriter
import com.decalove.app.ui.theme.DecaLoveTheme
import com.decalove.app.ui.theme.Vn

@Composable
fun GameScreen(
    onLeave: () -> Unit,
    viewModel: GameViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val preferences by viewModel.preferences.collectAsStateWithLifecycle()
    DecaLoveTheme(highContrast = preferences.highContrast) {
        GameContent(
            state = state,
            viewModel = viewModel,
            onLeave = onLeave,
        )
    }
}

@Composable
private fun GameContent(
    state: GameViewState,
    viewModel: GameViewModel,
    onLeave: () -> Unit,
) {
    val preferences by viewModel.preferences.collectAsStateWithLifecycle()
    val haptics = LocalHapticFeedback.current
    var backlogOpen by rememberSaveable { mutableStateOf(false) }
    var settingsOpen by rememberSaveable { mutableStateOf(false) }
    var relationshipsVisible by rememberSaveable { mutableStateOf(true) }
    val snackbar = remember { SnackbarHostState() }

    fun haptic(type: HapticFeedbackType = HapticFeedbackType.TextHandleMove) {
        if (preferences.haptics) haptics.performHapticFeedback(type)
    }

    // Reading is a deliberate, sustained activity; do not let the screen sleep in the
    // middle of a decision. Leaving the screen releases the flag.
    val view = LocalView.current
    DisposableEffect(view) {
        view.keepScreenOn = true
        onDispose { view.keepScreenOn = false }
    }

    BackHandler(enabled = !state.typing && !backlogOpen && !settingsOpen) {
        onLeave()
    }

    LaunchedEffect(state.notice) {
        val notice = state.notice ?: return@LaunchedEffect
        snackbar.showSnackbar(notice)
        viewModel.clearNotice()
    }

    Box(Modifier.fillMaxSize().background(Vn.Ink)) {
        when {
            state.phase == Phase.BOOT -> BootScreen(state)
            state.phase == Phase.INTRO -> IntroScreen(state, viewModel)
            state.phase == Phase.OFFLINE -> OfflineScreen(state.message, viewModel, onLeave)
            state.phase == Phase.EXPIRED -> ExpiredScreen(onLeave)
            else -> StoryStage(
                state = state,
                viewModel = viewModel,
                onLeave = onLeave,
                onBacklog = { backlogOpen = true },
                onSettings = { settingsOpen = true },
                relationshipsVisible = relationshipsVisible,
                onToggleRelationships = { relationshipsVisible = !relationshipsVisible },
                haptic = { type -> haptic(type) },
            )
        }

        SnackbarHost(
            hostState = snackbar,
            modifier = Modifier
                .align(Alignment.TopCenter)
                .statusBarsPadding()
                .padding(top = 64.dp, start = 18.dp, end = 18.dp),
        )
    }

    if (backlogOpen) {
        BacklogSheet(
            history = state.history,
            world = state.world,
            playerName = state.player?.name ?: "You",
            onDismiss = { backlogOpen = false },
        )
    }
    if (settingsOpen) {
        ReadingSettingsSheet(
            preferences = preferences,
            onTextSpeed = viewModel::setTextSpeed,
            onAutoPlay = viewModel::setAutoPlay,
            onAutoPlayDelay = viewModel::setAutoPlayDelay,
            onFontScale = viewModel::setFontScale,
            onOpacity = viewModel::setDialogueOpacity,
            onHighContrast = viewModel::setHighContrast,
            onReducedMotion = viewModel::setReducedMotion,
            onTextOnly = viewModel::setTextOnlyMode,
            onHaptics = viewModel::setHaptics,
            onLeftHanded = viewModel::setLeftHanded,
            onSkipRead = viewModel::setSkipRead,
            onDismiss = { settingsOpen = false },
        )
    }
    if (state.typing) {
        val presentCast = state.scene?.presentCharacters.orEmpty()
            .mapNotNull { state.world?.character(it)?.name?.substringBefore(' ') }
            .joinToString(", ")
        FreeTextSheet(
            busy = state.busy,
            contextLabel = presentCast.takeIf { it.isNotBlank() }?.let { "Present: $it" },
            onSubmit = viewModel::submitFreeText,
            onDismiss = viewModel::closeTyping,
        )
    }
    state.error?.let { error ->
        PlaybackErrorDialog(
            error = error,
            onRetry = viewModel::retry,
            onLeave = onLeave,
        )
    }
}

@Composable
private fun StoryStage(
    state: GameViewState,
    viewModel: GameViewModel,
    onLeave: () -> Unit,
    onBacklog: () -> Unit,
    onSettings: () -> Unit,
    relationshipsVisible: Boolean,
    onToggleRelationships: () -> Unit,
    haptic: (HapticFeedbackType) -> Unit,
) {
    val preferences by viewModel.preferences.collectAsStateWithLifecycle()
    val step = state.current
    val ambient = state.ambient
    val ending = step?.isEnding == true || state.phase == Phase.ENDED
    val waiting = state.waiting && step == null
    val lineText = when {
        ambient != null -> ambient
        step != null -> step.displayText
        waiting -> "The story is still turning…"
        else -> ""
    }
    val speakerId = if (ambient == null) step?.dialogue?.speaker else null
    val speaker = state.world?.character(speakerId)?.name
        ?: speakerId?.let(::humanise)
    val speakerColor = state.world?.character(speakerId)?.palette?.firstOrNull()
        ?.let(::safeColor) ?: Vn.RoseSoft
    val narration = ambient != null || step?.dialogue == null
    val key = if (ambient != null) "ambient:${state.ambientSeen}:$lineText" else "${step?.stepId}:$lineText"
    val typed = rememberTypewriter(
        text = lineText,
        charactersPerSecond = preferences.textSpeedCps,
        reducedMotion = preferences.reducedMotion,
        key = key,
    )

    LaunchedEffect(typed.done, step?.stepId, ambient) {
        if (typed.done && step != null && ambient == null) {
            viewModel.markRead(step.stepId)
        }
    }

    LaunchedEffect(step?.stepId, preferences.skipRead) {
        if (preferences.skipRead && step != null && step.stepId in state.readStepIds) {
            typed.complete()
        }
    }

    LaunchedEffect(
        typed.done,
        preferences.autoPlay,
        state.deciding,
        state.typing,
        state.busy,
        state.waiting,
        state.error,
        state.phase,
    ) {
        if (preferences.autoPlay && typed.done && !state.deciding && !state.typing &&
            !state.busy && !state.waiting && state.error == null &&
            state.phase == Phase.STORY && !ending
        ) {
            kotlinx.coroutines.delay(preferences.autoPlayDelayMs.toLong())
            viewModel.advance()
        }
    }

    fun advanceFromStage() {
        if (state.phase != Phase.STORY || state.deciding || state.typing ||
            state.busy || state.error != null
        ) {
            return
        }
        if (!typed.done) {
            typed.complete()
            haptic(HapticFeedbackType.TextHandleMove)
            return
        }
        haptic(HapticFeedbackType.LongPress)
        viewModel.advance()
    }

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val compact = maxWidth < 620.dp
        val landscape = maxWidth > maxHeight
        StageArtwork(
            step = step,
            world = state.world,
            scene = state.scene,
            assets = viewModel.assets,
            textOnly = preferences.textOnlyMode,
            reducedMotion = preferences.reducedMotion,
        )

        // The whole stage is the advance target, as in Ren'Py. Later siblings (buttons,
        // choices) receive their taps first.
        Box(
            Modifier
                .fillMaxSize()
                .clickable(
                    interactionSource = remember { MutableInteractionSource() },
                    indication = null,
                ) { advanceFromStage() }
                .semantics { contentDescription = "Story stage. Tap to reveal or continue." },
        )

        Row(
            Modifier
                .fillMaxWidth()
                .statusBarsPadding()
                .padding(horizontal = 14.dp, vertical = 10.dp),
            verticalAlignment = Alignment.Top,
        ) {
            val controls: @Composable () -> Unit = {
                Row(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    IconPill(onClick = onToggleRelationships, description = "Toggle relationships") {
                        Icon(Icons.Outlined.FavoriteBorder, null, tint = Vn.RoseSoft)
                    }
                    IconPill(onClick = onBacklog, description = "Open story log") {
                        Icon(Icons.Outlined.MenuBook, null, tint = Vn.Paper)
                    }
                    IconPill(onClick = onSettings, description = "Reading settings") {
                        Icon(Icons.Outlined.Tune, null, tint = Vn.Paper)
                    }
                    IconPill(onClick = onLeave, description = "Leave story") {
                        Icon(Icons.Outlined.Home, null, tint = Vn.Paper)
                    }
                }
            }
            if (preferences.leftHanded) {
                controls()
                Spacer(Modifier.weight(1f))
                SceneBadge(state, alignEnd = true)
            } else {
                SceneBadge(state, alignEnd = false)
                Spacer(Modifier.weight(1f))
                controls()
            }
        }

        val hudVisible = relationshipsVisible && !state.deciding && !state.typing &&
            state.standing.isNotEmpty()
        AnimatedVisibility(
            visible = hudVisible,
            modifier = Modifier
                .align(if (preferences.leftHanded) Alignment.TopStart else Alignment.TopEnd)
                .statusBarsPadding()
                .padding(
                    top = 64.dp,
                    start = if (preferences.leftHanded) 14.dp else 0.dp,
                    end = if (preferences.leftHanded) 0.dp else 14.dp,
                ),
            enter = fadeIn(),
            exit = fadeOut(),
        ) {
            RelationshipHud(
                standing = state.standing,
                delta = state.standingDelta,
                world = state.world,
                compact = compact,
                reducedMotion = preferences.reducedMotion,
            )
        }

        if (ending) {
            EndingBanner(
                modifier = Modifier
                    .align(Alignment.TopCenter)
                    .statusBarsPadding()
                    .padding(top = 84.dp),
                onLeave = onLeave,
            )
        }

        if (state.deciding) {
            DecisionPanel(
                state = state,
                compact = compact,
                landscape = landscape,
                maxHeight = maxHeight,
                reducedMotion = preferences.reducedMotion,
                fontScale = preferences.fontScale,
                onChoose = { id ->
                    haptic(HapticFeedbackType.LongPress)
                    viewModel.choose(id)
                },
                onWrite = {
                    haptic(HapticFeedbackType.TextHandleMove)
                    viewModel.openTyping()
                },
                onRetry = viewModel::retry,
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .navigationBarsPadding()
                    .padding(horizontal = 14.dp, vertical = 12.dp),
            )
        } else {
            Column(
                Modifier
                    .align(Alignment.BottomCenter)
                    .navigationBarsPadding()
                    .padding(horizontal = if (compact) 12.dp else 26.dp, vertical = 12.dp)
                    .widthIn(max = 900.dp),
            ) {
                DialogueBox(
                    speaker = speaker,
                    speakerColor = speakerColor,
                    text = typed.shown,
                    fullText = lineText,
                    done = typed.done,
                    narration = narration,
                    ambient = ambient != null || waiting,
                    showAdvanceHint = typed.done && !state.busy && state.error == null &&
                        !ending && !state.waiting,
                    dialogueOpacity = preferences.dialogueOpacity,
                    fontScale = preferences.fontScale,
                    reducedMotion = preferences.reducedMotion,
                    highContrast = preferences.highContrast,
                )
                if (state.busy && step == null) {
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .padding(top = 8.dp),
                        horizontalArrangement = Arrangement.Center,
                    ) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(18.dp),
                            strokeWidth = 1.5.dp,
                            color = Vn.Gold,
                        )
                    }
                }
            }
        }

        if (state.hasUnsentSubmission && !state.deciding) {
            UnsentAnswerCard(
                text = state.unsentText,
                onRetry = viewModel::retry,
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .navigationBarsPadding()
                    .padding(horizontal = 16.dp, vertical = 16.dp)
                    .widthIn(max = 560.dp),
            )
        }
    }
}

@Composable
private fun SceneBadge(state: GameViewState, alignEnd: Boolean) {
    val scene = state.scene
    val location = state.world?.location(scene?.location)?.name
        ?: scene?.location?.let(::humanise)
        ?: state.world?.title
        ?: "DecaLove"
    val detail = buildString {
        scene?.let {
            append("Day ${it.day}")
            append(" · ${it.weekday}")
            append(" · ${it.timeOfDay.replace('_', ' ').replaceFirstChar { c -> c.titlecase() }}")
        }
        if (isNotEmpty() && scene?.arc?.isNotBlank() == true) append(" · ")
        scene?.arc?.takeIf { it.isNotBlank() }?.let {
            append(it.replace('_', ' ').replaceFirstChar { c -> c.titlecase() })
        }
    }
    Column(
        Modifier
            .widthIn(max = 260.dp)
            .clip(RoundedCornerShape(12.dp))
            .background(Color.Black.copy(alpha = 0.38f))
            .padding(horizontal = 12.dp, vertical = 8.dp),
        horizontalAlignment = if (alignEnd) Alignment.End else Alignment.Start,
    ) {
        Text(
            location,
            style = MaterialTheme.typography.titleMedium,
            color = Vn.Paper,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        if (detail.isNotBlank()) {
            Spacer(Modifier.height(2.dp))
            Text(
                detail,
                style = MaterialTheme.typography.labelMedium,
                color = Color.White.copy(alpha = 0.52f),
                fontSize = 9.sp,
                maxLines = 1,
            )
        }
        Spacer(Modifier.height(4.dp))
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            Box(
                Modifier
                    .size(5.dp)
                    .background(if (state.networkOnline) Vn.Jade else Vn.Danger, RoundedCornerShape(50)),
            )
            Text(
                if (state.networkOnline) "Story linked" else "Offline",
                style = MaterialTheme.typography.labelMedium,
                color = Color.White.copy(alpha = 0.45f),
                fontSize = 8.sp,
            )
        }
    }
}

@Composable
private fun DecisionPanel(
    state: GameViewState,
    compact: Boolean,
    landscape: Boolean,
    maxHeight: androidx.compose.ui.unit.Dp,
    reducedMotion: Boolean,
    fontScale: Float,
    onChoose: (String) -> Unit,
    onWrite: () -> Unit,
    onRetry: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val step = state.current
    val prompt = step?.narration?.takeIf { it.isNotBlank() } ?: step?.displayText.orEmpty()
    Column(
        modifier
            .widthIn(max = 760.dp)
            .fillMaxWidth()
            .clip(RoundedCornerShape(18.dp))
            .background(Vn.Ink.copy(alpha = 0.90f))
            .padding(horizontal = if (compact) 14.dp else 20.dp, vertical = 16.dp),
    ) {
        Text(
            "YOUR MOVE",
            style = MaterialTheme.typography.labelMedium,
            color = Vn.Gold.copy(alpha = 0.82f),
            fontSize = 9.sp,
        )
        if (prompt.isNotBlank()) {
            Spacer(Modifier.height(5.dp))
            Text(
                prompt,
                style = MaterialTheme.typography.bodyLarge.copy(
                    fontSize = ((if (compact) 16f else 18f) * fontScale).sp,
                    lineHeight = ((if (compact) 23f else 26f) * fontScale).sp,
                ),
                color = MaterialTheme.colorScheme.onSurface,
                maxLines = 5,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(Modifier.height(12.dp))

        if (state.hasUnsentSubmission) {
            UnsentAnswerCard(text = state.unsentText, onRetry = onRetry)
        } else {
            Box(
                Modifier
                    .fillMaxWidth()
                    .heightIn(max = maxHeight * (if (landscape) 0.42f else 0.50f)),
            ) {
                if (step?.type == StepType.PROMPT && step.nextChoices.isEmpty()) {
                    PrimaryAction(
                        text = "Write your answer",
                        onClick = onWrite,
                        enabled = !state.busy,
                        modifier = Modifier.fillMaxWidth(),
                    )
                } else {
                    ChoiceMenu(
                        choices = step?.nextChoices.orEmpty(),
                        enabled = !state.busy,
                        reducedMotion = reducedMotion,
                        fontScale = fontScale,
                        onChoose = onChoose,
                        onWriteOwn = onWrite,
                    )
                }
            }
        }

        if (state.busy) {
            Row(
                Modifier
                    .fillMaxWidth()
                    .padding(top = 10.dp),
                horizontalArrangement = Arrangement.Center,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                CircularProgressIndicator(
                    modifier = Modifier.size(16.dp),
                    strokeWidth = 1.5.dp,
                    color = Vn.Gold,
                )
                Spacer(Modifier.width(8.dp))
                Text(
                    "Sending your answer…",
                    style = MaterialTheme.typography.labelMedium,
                    color = Vn.Mist,
                )
            }
        }
    }
}

@Composable
private fun IntroScreen(state: GameViewState, viewModel: GameViewModel) {
    val preferences by viewModel.preferences.collectAsStateWithLifecycle()
    val text = com.decalove.app.domain.playback.INTRO_LINES
        .getOrElse(state.introIndex) { "" }
    val typed = rememberTypewriter(
        text = text,
        charactersPerSecond = preferences.textSpeedCps,
        reducedMotion = preferences.reducedMotion,
        key = "intro:${state.introIndex}",
    )
    val location = state.world?.openingLocation
    val candidates = remember(location) {
        viewModel.assets.staticBackgroundCandidates(location)
    }
    MenuBackdrop(
        candidates = candidates,
        palette = state.world?.location(location)?.palette.orEmpty(),
    ) {
        Box(
            Modifier
                .fillMaxSize()
                .clickable(
                    interactionSource = remember { MutableInteractionSource() },
                    indication = null,
                ) {
                    if (!typed.done) typed.complete() else viewModel.nextIntro()
                },
        ) {
            Column(
                Modifier
                    .align(Alignment.BottomCenter)
                    .navigationBarsPadding()
                    .padding(horizontal = 24.dp, vertical = 42.dp)
                    .widthIn(max = 760.dp),
            ) {
                Text(
                    typed.shown,
                    style = MaterialTheme.typography.headlineMedium.copy(
                        fontStyle = FontStyle.Italic,
                        lineHeight = 38.sp,
                    ),
                    color = Vn.Paper,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(22.dp))
                Text(
                    if (typed.done) "Tap to continue" else "",
                    modifier = Modifier.fillMaxWidth(),
                    style = MaterialTheme.typography.labelMedium,
                    color = Vn.Gold.copy(alpha = 0.72f),
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}

@Composable
private fun BootScreen(state: GameViewState) {
    MenuBackdrop(
        candidates = emptyList(),
        palette = state.world?.location(state.world?.openingLocation)?.palette.orEmpty(),
    ) {
        Column(
            Modifier
                .align(Alignment.Center)
                .padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                "DecaLove",
                style = MaterialTheme.typography.displayMedium,
                color = Vn.Paper,
            )
            Spacer(Modifier.height(18.dp))
            CircularProgressIndicator(
                modifier = Modifier.size(26.dp),
                strokeWidth = 1.5.dp,
                color = Vn.Gold,
            )
            Spacer(Modifier.height(14.dp))
            Text(
                "Opening the story…",
                style = MaterialTheme.typography.bodyMedium,
                color = Vn.Mist,
            )
        }
    }
}

@Composable
private fun OfflineScreen(message: String?, viewModel: GameViewModel, onLeave: () -> Unit) {
    MenuBackdrop(candidates = emptyList(), palette = emptyList()) {
        VnGlassPanel(
            Modifier
                .align(Alignment.Center)
                .padding(24.dp)
                .widthIn(max = 560.dp),
        ) {
            Column(Modifier.padding(24.dp)) {
                Text(
                    "Cannot reach the story engine",
                    style = MaterialTheme.typography.headlineMedium,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Spacer(Modifier.height(10.dp))
                Text(
                    message ?: "The connection was interrupted. Your place is saved.",
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(22.dp))
                PrimaryAction(
                    "Try again",
                    onClick = viewModel::reload,
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(8.dp))
                SecondaryAction(
                    "Story library",
                    onClick = onLeave,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

@Composable
private fun ExpiredScreen(onLeave: () -> Unit) {
    MenuBackdrop(candidates = emptyList(), palette = emptyList()) {
        VnGlassPanel(
            Modifier
                .align(Alignment.Center)
                .padding(24.dp)
                .widthIn(max = 560.dp),
        ) {
            Column(Modifier.padding(24.dp)) {
                Text(
                    "This story has closed",
                    style = MaterialTheme.typography.headlineMedium,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Spacer(Modifier.height(10.dp))
                Text(
                    "Stories that go uncontinued are cleared after a week. The people in this one have moved on.",
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(22.dp))
                PrimaryAction(
                    "Back to the library",
                    onClick = onLeave,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

@Composable
private fun EndingBanner(modifier: Modifier = Modifier, onLeave: () -> Unit) {
    VnGlassPanel(
        modifier.widthIn(max = 430.dp),
    ) {
        Column(
            Modifier.padding(horizontal = 24.dp, vertical = 16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                "The end",
                style = MaterialTheme.typography.headlineLarge,
                color = Vn.Gold,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                "This story is complete. It will stay in your library.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
            Spacer(Modifier.height(12.dp))
            PrimaryAction("Return to library", onClick = onLeave)
        }
    }
}

private fun humanise(id: String): String = id
    .split('_')
    .filter { it.isNotBlank() }
    .joinToString(" ") { part -> part.replaceFirstChar { it.titlecase() } }

private fun safeColor(raw: String): Color =
    runCatching { Color(android.graphics.Color.parseColor(raw)) }.getOrDefault(Vn.RoseSoft)