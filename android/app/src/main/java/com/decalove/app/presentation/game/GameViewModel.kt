package com.decalove.app.presentation.game

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.decalove.app.core.common.AppError
import com.decalove.app.core.common.AppLog
import com.decalove.app.core.common.AppResult
import com.decalove.app.core.network.AssetUrlResolver
import com.decalove.app.core.network.NetworkMonitor
import com.decalove.app.data.preferences.UserPreferences
import com.decalove.app.data.preferences.UserPreferencesRepository
import com.decalove.app.di.IoDispatcher
import com.decalove.app.domain.model.CachedPending
import com.decalove.app.domain.model.CachedPlayback
import com.decalove.app.domain.model.GameState
import com.decalove.app.domain.model.Opening
import com.decalove.app.domain.model.StepType
import com.decalove.app.domain.model.StoryStep
import com.decalove.app.domain.model.World
import com.decalove.app.domain.playback.GameReducer
import com.decalove.app.domain.playback.GameViewState
import com.decalove.app.domain.playback.INTRO_LINES
import com.decalove.app.domain.playback.LogEntry
import com.decalove.app.domain.playback.LogKind
import com.decalove.app.domain.playback.Phase
import com.decalove.app.domain.playback.PlaybackError
import com.decalove.app.domain.playback.PlaybackErrorKind
import com.decalove.app.domain.playback.PlaybackRules
import com.decalove.app.domain.playback.Source
import com.decalove.app.domain.playback.Stage
import com.decalove.app.domain.repository.StoryRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import javax.inject.Inject

@HiltViewModel
class GameViewModel @Inject constructor(
    savedStateHandle: SavedStateHandle,
    private val repository: StoryRepository,
    private val preferencesRepository: UserPreferencesRepository,
    private val networkMonitor: NetworkMonitor,
    val assets: AssetUrlResolver,
    @IoDispatcher private val io: CoroutineDispatcher,
) : ViewModel() {

    private val gameId: String = checkNotNull(savedStateHandle["gameId"])
    private val isNew: Boolean = savedStateHandle["isNew"] ?: false

    private val _state = MutableStateFlow(GameViewState(gameId = gameId))
    val state: StateFlow<GameViewState> = _state.asStateFlow()

    val preferences: StateFlow<UserPreferences> = preferencesRepository.preferences.stateIn(
        viewModelScope,
        SharingStarted.WhileSubscribed(5_000),
        UserPreferences(),
    )

    private val persistChannel = Channel<GameViewState>(Channel.UNLIMITED)
    private val fetching = AtomicBoolean(false)
    private val submitting = AtomicBoolean(false)
    private var pollJob: Job? = null
    private var loadJob: Job? = null
    private var pendingHandoff = false
    private var lastSyncedStepId: String? = null
    private var lastPersistedKey: String? = null
    private var unsentPending: CachedPending? = null
    private var pendingAttempted = false

    init {
        viewModelScope.launch(io) {
            for (snapshot in persistChannel) {
                runCatching { persistNow(snapshot) }
                    .onFailure { AppLog.w(TAG, "could not persist reading position") }
            }
        }
        viewModelScope.launch {
            var wasOnline = networkMonitor.online.value
            networkMonitor.online.collect { online ->
                val previous = _state.value
                publish(previous.copy(networkOnline = online), allowNetwork = false)
                if (online && !wasOnline && previous.phase == Phase.OFFLINE) load()
                wasOnline = online
            }
        }
        load()
    }

    // -- boot ------------------------------------------------------------------------

    private fun load() {
        loadJob?.cancel()
        lastSyncedStepId = null
        lastPersistedKey = null
        loadJob = viewModelScope.launch {
            if (_state.value.phase != Phase.OFFLINE) {
                _state.value = GameViewState(
                    gameId = gameId,
                    phase = Phase.BOOT,
                    networkOnline = networkMonitor.online.value,
                )
            } else {
                publish(_state.value.copy(phase = Phase.BOOT), allowNetwork = false)
            }

            val cachedWorld = repository.cachedWorld()

            // New Game must play the authored opening before any generated content is
            // ready. The create response is already in Room; show the intro/setup from
            // that snapshot immediately, then refresh standing in the background.
            if (isNew) {
                val quick = repository.loadCachedPlayback(gameId)
                val quickGame = quick?.game
                if (quick != null && quickGame != null &&
                    quick.stage == Stage.OPENING && quickGame.currentStepIndex < 0 &&
                    quick.lastReadIndex < 0
                ) {
                    val initial = GameViewState(
                        gameId = gameId,
                        world = cachedWorld,
                        player = quickGame.player,
                        scene = quickGame.scene,
                        standing = quickGame.characters,
                        readStepIds = quick.readStepIds,
                        phase = Phase.INTRO,
                        source = Source.OPENING,
                        stage = Stage.OPENING,
                        networkOnline = networkMonitor.online.value,
                    )
                    publish(initial, allowNetwork = false)
                    val refreshed = repository.getGame(gameId)
                    if (refreshed is AppResult.Success) {
                        publish(GameReducer.synced(_state.value, refreshed.data), allowNetwork = false)
                    }
                    return@launch
                }
            }

            val remote = repository.getGame(gameId)
            if (remote is AppResult.Failure && remote.error is AppError.NotFound) {
                publish(GameReducer.expired(_state.value), allowNetwork = false)
                return@launch
            }
            val cached = repository.loadCachedPlayback(gameId)
            val game = (remote as? AppResult.Success)?.data ?: cached?.game
            if (game == null) {
                publish(
                    GameReducer.offline(
                        _state.value,
                        "Cannot reach the story service. Open a story you have already read, or try again.",
                    ),
                    allowNetwork = false,
                )
                return@launch
            }

            var world: World? = cachedWorld
            if (world == null) {
                world = (repository.world() as? AppResult.Success)?.data
            }

            val remoteDown = remote is AppResult.Failure
            unsentPending = cached?.pending
            pendingAttempted = false
            val effectiveStage = effectiveStage(game, cached)
            if (cached != null && effectiveStage != cached.stage) {
                repository.setStage(gameId, effectiveStage)
            }

            var next = GameViewState(
                gameId = gameId,
                world = world,
                player = game.player,
                scene = game.scene,
                standing = game.characters,
                history = cached?.history.orEmpty(),
                readStepIds = cached?.readStepIds.orEmpty(),
                // Prefer the last cached step over the server cursor: WEB_MODE can
                // replay the gap, while the non-web deployment simply continues from
                // its cursor. Using the cursor here would skip the replay window.
                lastReceivedIndex = cached?.steps?.maxOfOrNull { it.index }
                    ?: game.currentStepIndex,
                networkOnline = networkMonitor.online.value,
                hasUnsentSubmission = unsentPending != null,
                unsentText = unsentPending?.text,
            )

            next = when (effectiveStage) {
                Stage.OPENING -> {
                    val resumeAt = cached?.lastReadIndex ?: -1
                    when {
                        resumeAt in Opening.beforeChoice.indices -> {
                            val current = Opening.beforeChoice[resumeAt]
                            val rest = Opening.beforeChoice.drop(resumeAt + 1)
                            GameReducer.present(
                                next.copy(
                                    source = Source.OPENING,
                                    stage = if (current.isBlocking) Stage.OPENING_CHOICE else Stage.OPENING,
                                    phase = Phase.STORY,
                                    current = null,
                                    buffer = emptyList(),
                                    deciding = false,
                                ),
                                current,
                                rest,
                            )
                        }

                        isNew && game.currentStepIndex < 0 -> next.copy(
                            source = Source.OPENING,
                            stage = Stage.OPENING,
                            phase = Phase.INTRO,
                        )

                        else -> GameReducer.startOpening(
                            next.copy(
                                source = Source.OPENING,
                                stage = Stage.OPENING,
                                phase = Phase.STORY,
                            ),
                            Opening.beforeChoice,
                            Stage.OPENING,
                        )
                    }
                }

                Stage.OPENING_CHOICE -> {
                    val history = mergeHistory(
                        next.history,
                        openingHistory(Opening.beforeChoice.dropLast(1)),
                    )
                    val choice = Opening.beforeChoice.last()
                    GameReducer.present(
                        next.copy(
                            source = Source.OPENING,
                            stage = Stage.OPENING_CHOICE,
                            phase = Phase.STORY,
                            history = history,
                        ),
                        choice,
                        emptyList(),
                    )
                }

                Stage.OPENING_TAIL -> {
                    val prefix = Opening.beforeChoice.dropLast(1)
                    val history = mergeHistory(next.history, openingHistory(prefix))
                    val resumeIndex = (cached?.lastReadIndex ?: -1)
                        .coerceIn(Opening.CHOICE_STEP + 1, Opening.LAST_STEP)
                    val current = Opening.afterChoice.firstOrNull { it.index == resumeIndex }
                        ?: Opening.afterChoice.first()
                    val rest = Opening.afterChoice.filter { it.index > current.index }
                    GameReducer.present(
                        next.copy(
                            source = Source.OPENING,
                            stage = Stage.OPENING_TAIL,
                            phase = Phase.STORY,
                            history = history,
                            current = null,
                            buffer = emptyList(),
                            deciding = false,
                        ),
                        current,
                        rest,
                    )
                }

                Stage.API -> {
                    val session = cached
                    val current = session?.steps
                        ?.lastOrNull { it.index <= session.lastReadIndex }
                        ?: session?.steps?.firstOrNull()
                    val buffer = if (current != null) {
                        session?.steps?.filter { it.index > current.index }.orEmpty()
                    } else {
                        emptyList()
                    }
                    val history = mergeHistory(
                        next.history,
                        if (current != null) {
                            openingHistoryOf(session?.steps.orEmpty(), current.index)
                        } else {
                            emptyList()
                        },
                    )
                    next.copy(
                        source = Source.API,
                        stage = if (game.ended) Stage.ENDED else Stage.API,
                        phase = if (game.ended) Phase.ENDED else Phase.STORY,
                        history = history,
                        current = current,
                        buffer = buffer,
                        deciding = current?.isBlocking == true && !game.ended,
                        waiting = current == null && !game.ended,
                        seenEnding = game.ended,
                        ended = game.ended,
                        notice = if (remoteDown) "Offline — showing pages saved on this device." else null,
                        error = null,
                    )
                }

                Stage.ENDED -> next.copy(
                    source = Source.API,
                    stage = Stage.ENDED,
                    phase = Phase.ENDED,
                    history = mergeHistory(
                        next.history,
                        openingHistoryOf(cached?.steps.orEmpty(), Int.MAX_VALUE),
                    ),
                    current = cached?.steps?.lastOrNull(),
                    buffer = emptyList(),
                    deciding = false,
                    waiting = false,
                    seenEnding = true,
                    ended = true,
                )
            }

            publish(next, allowNetwork = false)
            resumeOrFetchAfterLoad(next)
        }
    }

    private suspend fun resumeOrFetchAfterLoad(loaded: GameViewState) {
        val pending = unsentPending
        if (pending != null) {
            when {
                loaded.stage == Stage.OPENING_TAIL || loaded.phase == Phase.ENDED -> {
                    clearPending(pending.requestId)
                }

                loaded.source == Source.OPENING && !loaded.deciding -> {
                    // The player has not reached the choice yet. Keep the answer; it
                    // will be offered when the choice step is presented.
                }

                loaded.source == Source.API && loaded.current?.isBlocking != true -> {
                    clearPending(pending.requestId)
                    if (loaded.waiting) fetchBatch(foreground = true)
                }

                networkMonitor.online.value -> {
                    pendingAttempted = true
                    resumePending(pending)
                }
            }
            return
        }
        if (loaded.waiting && loaded.source == Source.API) fetchBatch(foreground = true)
    }

    // -- player input ----------------------------------------------------------------

    fun nextIntro() {
        val current = _state.value
        if (current.phase != Phase.INTRO) return
        if (current.introIndex + 1 >= INTRO_LINES.size) startOpening()
        else publish(current.copy(introIndex = current.introIndex + 1), allowNetwork = false)
    }

    private fun startOpening() {
        val current = _state.value
        val started = GameReducer.startOpening(
            current.copy(
                phase = Phase.STORY,
                source = Source.OPENING,
                stage = Stage.OPENING,
                current = null,
                buffer = emptyList(),
                deciding = false,
                typing = false,
                waiting = false,
            ),
            Opening.beforeChoice,
            Stage.OPENING,
        )
        publish(started)
    }

    fun advance() {
        val current = _state.value
        if (current.phase != Phase.STORY || current.deciding || current.typing ||
            current.busy || current.error != null || submitting.get()
        ) {
            return
        }
        if (current.buffer.isNotEmpty()) {
            publish(GameReducer.advance(current))
            return
        }
        if (current.source == Source.OPENING) {
            if (current.stage == Stage.OPENING_TAIL) handoff()
            else if (current.current == null) startOpening()
            return
        }
        fetchBatch(foreground = true)
    }

    fun choose(choiceId: String) {
        val current = _state.value
        if (!current.deciding || current.typing || current.busy || current.error != null ||
            current.hasUnsentSubmission || submitting.get()
        ) {
            return
        }
        val step = current.current ?: return
        if (step.type != StepType.CHOICE) return
        val choice = step.nextChoices.firstOrNull { it.id == choiceId } ?: return
        submit(
            kind = SubmissionKind.CHOICE,
            text = choice.text,
            choiceId = choice.id,
            stepId = if (current.source == Source.API) step.stepId else null,
            source = current.source,
        )
    }

    fun submitFreeText(text: String) {
        val current = _state.value
        val said = text.trim()
        if (!current.deciding || current.busy || current.error != null ||
            current.hasUnsentSubmission || submitting.get()
        ) {
            return
        }
        if (said.isEmpty()) {
            closeTyping()
            return
        }
        val clipped = said.take(600)
        submit(
            kind = SubmissionKind.ACTION,
            text = clipped,
            choiceId = null,
            stepId = if (current.source == Source.API) current.current?.stepId else null,
            source = current.source,
        )
    }

    fun openTyping() {
        publish(GameReducer.typing(_state.value, true), allowNetwork = false)
    }

    fun closeTyping() {
        publish(GameReducer.typing(_state.value, false), allowNetwork = false)
    }

    fun reload() {
        load()
    }

    fun retry() {
        if (_state.value.phase == Phase.OFFLINE) {
            load()
            return
        }
        if (submitting.get() || fetching.get() || _state.value.busy) return
        viewModelScope.launch {
            val current = _state.value
            val pending = runCatching { repository.pending(gameId) }.getOrNull()
                ?: unsentPending
            if (pending != null) {
                unsentPending = pending
                pendingAttempted = true
                publish(current.copy(error = null), allowNetwork = false)
                resumePending(pending)
                return@launch
            }
            if (pendingHandoff) {
                publish(current.copy(error = null), allowNetwork = false)
                handoff()
                return@launch
            }
            val kind = current.error?.kind
            publish(GameReducer.retry(current), allowNetwork = false)
            when {
                kind == PlaybackErrorKind.GENERATION -> retryGeneration()
                current.source == Source.OPENING && current.stage == Stage.OPENING_TAIL -> handoff()
                else -> fetchBatch(foreground = true)
            }
        }
    }

    fun markRead(stepId: String) {
        if (stepId in _state.value.readStepIds) return
        publish(GameReducer.markRead(_state.value, stepId), allowNetwork = false)
        viewModelScope.launch(io) {
            runCatching { repository.markRead(gameId, stepId) }
                .onFailure { AppLog.w(TAG, "could not mark a step read") }
        }
    }

    fun setTextSpeed(value: Int) = viewModelScope.launch { preferencesRepository.setTextSpeed(value) }
    fun setAutoPlay(value: Boolean) = viewModelScope.launch { preferencesRepository.setAutoPlay(value) }
    fun setAutoPlayDelay(value: Int) = viewModelScope.launch { preferencesRepository.setAutoPlayDelay(value) }
    fun setFontScale(value: Float) = viewModelScope.launch { preferencesRepository.setFontScale(value) }
    fun setDialogueOpacity(value: Float) = viewModelScope.launch { preferencesRepository.setDialogueOpacity(value) }
    fun setHighContrast(value: Boolean) = viewModelScope.launch { preferencesRepository.setHighContrast(value) }
    fun setReducedMotion(value: Boolean) = viewModelScope.launch { preferencesRepository.setReducedMotion(value) }
    fun setTextOnlyMode(value: Boolean) = viewModelScope.launch { preferencesRepository.setTextOnlyMode(value) }
    fun setHaptics(value: Boolean) = viewModelScope.launch { preferencesRepository.setHaptics(value) }
    fun setLeftHanded(value: Boolean) = viewModelScope.launch { preferencesRepository.setLeftHanded(value) }
    fun setSkipRead(value: Boolean) = viewModelScope.launch { preferencesRepository.setSkipRead(value) }

    fun clearNotice() {
        if (_state.value.notice != null) {
            publish(_state.value.copy(notice = null), allowNetwork = false)
        }
    }

    // -- submissions -----------------------------------------------------------------

    private enum class SubmissionKind { CHOICE, ACTION }

    private fun submit(
        kind: SubmissionKind,
        text: String,
        choiceId: String?,
        stepId: String?,
        source: Source,
    ) {
        val requestId = UUID.randomUUID().toString()
        unsentPending = CachedPending(
            requestId = requestId,
            gameId = gameId,
            kind = kind.name.lowercase(),
            stepId = stepId,
            choiceId = choiceId,
            text = text,
            source = source.name,
        )
        pendingAttempted = true
        performSubmission(
            requestId = requestId,
            kind = kind,
            text = text,
            choiceId = choiceId,
            stepId = stepId,
            source = source,
            alreadySaved = false,
        )
    }

    private fun resumePending(pending: CachedPending) {
        val kind = runCatching { SubmissionKind.valueOf(pending.kind.uppercase()) }.getOrNull()
        if (kind == null) {
            viewModelScope.launch { clearPending(pending.requestId) }
            return
        }
        val text = pending.text ?: findChoiceText(pending.choiceId) ?: ""
        val source = runCatching { Source.valueOf(pending.source) }.getOrDefault(_state.value.source)
        performSubmission(
            requestId = pending.requestId,
            kind = kind,
            text = text,
            choiceId = pending.choiceId,
            stepId = pending.stepId,
            source = source,
            alreadySaved = true,
        )
    }

    private fun performSubmission(
        requestId: String,
        kind: SubmissionKind,
        text: String,
        choiceId: String?,
        stepId: String?,
        source: Source,
        alreadySaved: Boolean,
    ) {
        if (!submitting.compareAndSet(false, true)) return
        publish(
            _state.value.copy(
                busy = true,
                typing = false,
                error = null,
                hasUnsentSubmission = true,
                unsentText = text,
            ),
            allowNetwork = false,
        )
        viewModelScope.launch {
            try {
                if (!alreadySaved) {
                    runCatching {
                        repository.savePending(
                            requestId = requestId,
                            gameId = gameId,
                            kind = kind.name.lowercase(),
                            stepId = stepId,
                            choiceId = choiceId,
                            text = text,
                            source = source.name,
                        )
                    }
                }

                if (source == Source.OPENING) {
                    when (val skipped = repository.skipTo(gameId, Opening.CHOICE_STEP)) {
                        is AppResult.Failure -> {
                            handleSubmissionFailure(skipped.error, text)
                            return@launch
                        }
                        is AppResult.Success -> {
                            if (skipped.data.ended) {
                                clearPending(requestId)
                                publish(
                                    GameReducer.expired(_state.value.copy(busy = false)),
                                    allowNetwork = false,
                                )
                                return@launch
                            }
                            publish(
                                GameReducer.synced(_state.value, skipped.data).copy(busy = true),
                                allowNetwork = false,
                            )
                        }
                    }
                }

                val accepted = when {
                    kind == SubmissionKind.CHOICE && source == Source.API -> {
                        val id = choiceId
                        if (id == null || stepId == null) {
                            handleSubmissionFailure(AppError.Conflict, text)
                            return@launch
                        }
                        repository.submitChoice(gameId, stepId, id, requestId)
                    }
                    else -> repository.submitAction(
                        gameId = gameId,
                        text = text,
                        stepId = if (source == Source.API) stepId else null,
                        requestId = requestId,
                    )
                }

                when (accepted) {
                    is AppResult.Failure -> handleSubmissionFailure(accepted.error, text)
                    is AppResult.Success -> {
                        clearPending(requestId)
                        unsentPending = null
                        var next = GameReducer.decisionSubmitted(_state.value, text)
                        next = next.copy(hasUnsentSubmission = false, unsentText = null)
                        if (source == Source.OPENING) {
                            next = GameReducer.openingTail(next, Opening.afterChoice)
                            publish(next, allowNetwork = false)
                        } else {
                            next = next.copy(source = Source.API, stage = Stage.API)
                            publish(next, allowNetwork = false)
                            if (next.buffer.isEmpty() && next.current == null) {
                                fetchBatch(foreground = true)
                            } else {
                                maybePrefetch(next)
                            }
                        }
                    }
                }
            } catch (cancelled: kotlinx.coroutines.CancellationException) {
                throw cancelled
            } catch (unexpected: Throwable) {
                AppLog.w(TAG, "submission failed unexpectedly")
                publish(
                    GameReducer.submissionError(
                        _state.value,
                        "The answer could not be sent. It is saved on this device.",
                    ).copy(hasUnsentSubmission = true, unsentText = text, busy = false),
                    allowNetwork = false,
                )
            } finally {
                submitting.set(false)
                maybePrefetch(_state.value)
            }
        }
    }

    private fun handleSubmissionFailure(error: AppError, text: String) {
        if (error is AppError.NotFound) {
            publish(GameReducer.expired(_state.value), allowNetwork = false)
            return
        }
        if (error is AppError.Conflict) {
            val pending = unsentPending
            if (pending != null) viewModelScope.launch { clearPending(pending.requestId) }
            unsentPending = null
            publish(
                _state.value.copy(
                    busy = false,
                    error = null,
                    hasUnsentSubmission = false,
                    unsentText = null,
                    notice = "That answer was already received.",
                    current = null,
                    buffer = emptyList(),
                    deciding = false,
                    typing = false,
                    waiting = true,
                ),
                allowNetwork = false,
            )
            syncAndFetch()
            return
        }
        publish(
            GameReducer.submissionError(_state.value, error.message.orEmpty())
                .copy(hasUnsentSubmission = true, unsentText = text, busy = false),
            allowNetwork = false,
        )
    }

    private fun syncAndFetch() {
        viewModelScope.launch {
            when (val state = repository.getGame(gameId)) {
                is AppResult.Success -> {
                    publish(
                        GameReducer.synced(_state.value, state.data).copy(waiting = true),
                        allowNetwork = false,
                    )
                    fetchBatch(foreground = true)
                }
                is AppResult.Failure -> {
                    if (state.error is AppError.NotFound) {
                        publish(GameReducer.expired(_state.value), allowNetwork = false)
                    } else {
                        fetchBatch(foreground = true)
                    }
                }
            }
        }
    }

    private fun retryGeneration() {
        viewModelScope.launch {
            when (val accepted = repository.retryGeneration(gameId)) {
                is AppResult.Success -> fetchBatch(foreground = true)
                is AppResult.Failure -> {
                    if (accepted.error is AppError.Conflict) {
                        fetchBatch(foreground = true)
                    } else if (accepted.error is AppError.NotFound) {
                        publish(GameReducer.expired(_state.value), allowNetwork = false)
                    } else {
                        publish(
                            GameReducer.generationError(_state.value, accepted.error.message.orEmpty()),
                            allowNetwork = false,
                        )
                    }
                }
            }
        }
    }

    // -- opening handoff -------------------------------------------------------------

    private fun handoff() {
        if (!submitting.compareAndSet(false, true)) return
        pendingHandoff = true
        publish(
            _state.value.copy(busy = true, waiting = true, error = null),
            allowNetwork = false,
        )
        viewModelScope.launch {
            try {
                when (val skipped = repository.skipTo(gameId, Opening.LAST_STEP)) {
                    is AppResult.Failure -> {
                        if (skipped.error is AppError.NotFound) {
                            publish(GameReducer.expired(_state.value), allowNetwork = false)
                        } else {
                            publish(
                                GameReducer.submissionError(
                                    _state.value,
                                    skipped.error.message.orEmpty(),
                                ),
                                allowNetwork = false,
                            )
                        }
                    }
                    is AppResult.Success -> {
                        repository.setStage(gameId, Stage.API)
                        pendingHandoff = false
                        val synced = GameReducer.synced(_state.value, skipped.data)
                        publish(GameReducer.handoff(synced), allowNetwork = false)
                        fetchBatch(foreground = true)
                    }
                }
            } finally {
                submitting.set(false)
            }
        }
    }

    // -- delivery --------------------------------------------------------------------

    private fun fetchBatch(foreground: Boolean) {
        if (!fetching.compareAndSet(false, true)) {
            if (foreground && !_state.value.waiting) {
                publish(_state.value.copy(waiting = true), allowNetwork = false)
            }
            return
        }
        pollJob?.cancel()
        val snapshot = _state.value
        if (snapshot.source != Source.API || snapshot.phase != Phase.STORY ||
            snapshot.ended
        ) {
            fetching.set(false)
            return
        }
        if (foreground) {
            publish(
                snapshot.copy(busy = true, waiting = true, error = null),
                allowNetwork = false,
            )
        }
        viewModelScope.launch {
            val afterIndex = snapshot.lastReceivedIndex.takeIf { it >= 0 }
            val result = repository.fetchBatch(
                gameId = gameId,
                waitMs = if (foreground) PlaybackRules.LONG_POLL_MS else 0,
                afterIndex = afterIndex,
            )
            fetching.set(false)
            val latest = _state.value
            when (result) {
                is AppResult.Success -> {
                    val delivery = result.data
                    val effectiveForeground = foreground ||
                        (latest.waiting && latest.buffer.isEmpty() && latest.current == null)
                    val next = if (effectiveForeground) {
                        GameReducer.batchReceived(latest, delivery, true)
                    } else if (delivery.status == com.decalove.app.domain.model.DeliveryStatus.READY) {
                        GameReducer.appendBatch(latest, delivery)
                    } else {
                        latest
                    }
                    publish(next)
                }
                is AppResult.Failure -> {
                    val error = result.error
                    if (error is AppError.NotFound) {
                        publish(GameReducer.expired(latest), allowNetwork = false)
                    } else if (foreground) {
                        publish(
                            GameReducer.batchFailed(latest, error.message.orEmpty())
                                .copy(networkOnline = !error.isOffline),
                        )
                    } else if (latest.waiting) {
                        publish(latest)
                    }
                }
            }
        }
    }

    // -- state plumbing --------------------------------------------------------------

    private fun publish(nextState: GameViewState, allowNetwork: Boolean = true) {
        var next = nextState
        if (next.stage == Stage.OPENING &&
            next.current?.stepId == Opening.beforeChoice.last().stepId
        ) {
            next = next.copy(stage = Stage.OPENING_CHOICE)
        }
        val previous = _state.value
        _state.value = next
        val key = "${next.current?.stepId}:${next.stage}:${next.history.size}"
        if (key != lastPersistedKey) {
            lastPersistedKey = key
            persistChannel.trySend(next)
        }
        if (!allowNetwork) return
        schedulePoll(next)
        maybePrefetch(next)
        maybeSync(next)
        maybeResumePending(next)
    }

    private fun schedulePoll(state: GameViewState) {
        val shouldWait = state.source == Source.API &&
            state.phase == Phase.STORY &&
            state.waiting &&
            state.current == null &&
            state.buffer.isEmpty() &&
            !state.deciding &&
            !state.busy &&
            state.error == null &&
            !state.hasUnsentSubmission &&
            !submitting.get()
        if (!shouldWait) {
            pollJob?.cancel()
            return
        }
        if (fetching.get()) return
        pollJob?.cancel()
        pollJob = viewModelScope.launch {
            delay(state.retryAfterMs.coerceIn(200, 5_000).toLong())
            val latest = _state.value
            if (latest.source == Source.API && latest.waiting && latest.error == null &&
                !latest.deciding && !latest.busy && latest.current == null
            ) {
                fetchBatch(foreground = true)
            }
        }
    }

    private fun maybePrefetch(state: GameViewState) {
        if (state.source != Source.API || state.phase != Phase.STORY ||
            state.waiting || state.deciding || state.busy || state.error != null ||
            state.hasUnsentSubmission
        ) {
            return
        }
        if (state.buffer.isEmpty() || state.buffer.size > PlaybackRules.PREFETCH_THRESHOLD) return
        if (state.buffer.any { it.isBlocking || it.isEnding }) return
        if (fetching.get() || submitting.get()) return
        fetchBatch(foreground = false)
    }

    private fun maybeSync(state: GameViewState) {
        if (state.source != Source.API || !state.deciding) return
        val stepId = state.current?.stepId ?: return
        if (stepId == lastSyncedStepId) return
        lastSyncedStepId = stepId
        viewModelScope.launch {
            val result = repository.getGame(gameId)
            if (result is AppResult.Success && _state.value.current?.stepId == stepId) {
                publish(
                    GameReducer.synced(_state.value, result.data),
                    allowNetwork = false,
                )
            }
        }
    }

    private fun maybeResumePending(state: GameViewState) {
        val pending = unsentPending ?: return
        if (pendingAttempted) return
        if (state.source == Source.OPENING && state.deciding &&
            state.stage == Stage.OPENING_CHOICE && !state.busy &&
            networkMonitor.online.value
        ) {
            pendingAttempted = true
            resumePending(pending)
        }
    }

    private suspend fun clearPending(requestId: String) {
        runCatching { repository.clearPending(requestId) }
        unsentPending = null
        val current = _state.value
        publish(
            current.copy(hasUnsentSubmission = false, unsentText = null),
            allowNetwork = false,
        )
    }

    private suspend fun persistNow(state: GameViewState) {
        val id = state.gameId ?: return
        val current = state.current
        if (current != null) {
            repository.recordPresented(id, current, state.stage)
        } else if (state.stage == Stage.ENDED) {
            repository.setStage(id, Stage.ENDED)
        }
        // INSERT OR IGNORE makes this idempotent across retries and process death.
        state.history.takeLast(8).forEach { repository.appendHistory(id, it) }
    }

    private fun findChoiceText(choiceId: String?): String? {
        if (choiceId == null) return null
        return _state.value.current?.nextChoices?.firstOrNull { it.id == choiceId }?.text
            ?: Opening.beforeChoice.lastOrNull()?.nextChoices?.firstOrNull { it.id == choiceId }?.text
    }

    private fun effectiveStage(game: GameState, cached: CachedPlayback?): Stage {
        val stage = when {
            game.ended -> Stage.ENDED
            cached != null -> cached.stage
            game.currentStepIndex < 0 -> Stage.OPENING
            game.currentStepIndex < Opening.CHOICE_STEP -> Stage.OPENING
            game.currentStepIndex == Opening.CHOICE_STEP -> Stage.OPENING_CHOICE
            game.currentStepIndex <= Opening.LAST_STEP -> Stage.OPENING_TAIL
            else -> Stage.API
        }
        return when {
            stage == Stage.OPENING_CHOICE && game.currentStepIndex < Opening.CHOICE_STEP -> Stage.OPENING
            stage == Stage.OPENING_TAIL && game.currentStepIndex < Opening.CHOICE_STEP -> Stage.OPENING
            (stage == Stage.OPENING || stage == Stage.OPENING_CHOICE) &&
                game.currentStepIndex >= Opening.LAST_STEP -> Stage.API
            else -> stage
        }
    }

    private fun openingHistory(steps: List<StoryStep>): List<LogEntry> =
        steps.mapNotNull(::logFor)

    private fun openingHistoryOf(steps: List<StoryStep>, upToIndex: Int): List<LogEntry> =
        steps.filter { it.index <= upToIndex }.mapNotNull(::logFor)

    private fun logFor(step: StoryStep): LogEntry? {
        if (!step.dialogue?.text.isNullOrBlank()) {
            return LogEntry(
                id = step.stepId,
                kind = LogKind.DIALOGUE,
                speaker = step.dialogue.speaker,
                text = step.dialogue.text,
                index = step.index,
            )
        }
        if (!step.narration.isNullOrBlank()) {
            return LogEntry(
                id = step.stepId,
                kind = LogKind.NARRATION,
                speaker = null,
                text = step.narration,
                index = step.index,
            )
        }
        return null
    }

    private fun mergeHistory(vararg lists: List<LogEntry>): List<LogEntry> {
        val merged = ArrayList<LogEntry>()
        for (list in lists) merged.addAll(list)
        return merged
            .distinctBy { entry: LogEntry -> entry.id }
            .sortedBy { entry: LogEntry -> entry.index }
            .takeLast(80)
    }

    private companion object {
        const val TAG = "GameViewModel"
    }
}