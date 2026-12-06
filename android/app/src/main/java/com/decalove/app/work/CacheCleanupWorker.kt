package com.decalove.app.work

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import com.decalove.app.core.common.AppLog
import com.decalove.app.data.cache.GameCache
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import java.util.concurrent.TimeUnit

/**
 * Cached beats are read-only history; the engine's save is authoritative. Keeping a
 * month of them is enough to re-open a story offline, and older rows are pruned so a
 * long-lived install does not grow without bound.
 */
@HiltWorker
class CacheCleanupWorker @AssistedInject constructor(
    @Assisted context: Context,
    @Assisted params: WorkerParameters,
    private val cache: GameCache,
) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = runCatching {
        val now = System.currentTimeMillis()
        cache.prune(
            stepCutoff = now - TimeUnit.DAYS.toMillis(30),
            historyCutoff = now - TimeUnit.DAYS.toMillis(90),
        )
        Result.success()
    }.getOrElse {
        AppLog.w(TAG, "cache cleanup failed")
        Result.retry()
    }

    companion object {
        const val NAME = "decalove-cache-cleanup"
        private const val TAG = "CacheCleanup"
    }
}