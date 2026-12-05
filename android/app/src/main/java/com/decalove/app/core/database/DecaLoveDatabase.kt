package com.decalove.app.core.database

import androidx.room.Database
import androidx.room.RoomDatabase

@Database(
    entities = [
        GameSummaryEntity::class,
        GameSnapshotEntity::class,
        StoryStepEntity::class,
        HistoryEntryEntity::class,
        ReadStepEntity::class,
        PendingSubmissionEntity::class,
        WorldCacheEntity::class,
    ],
    version = 1,
    exportSchema = true,
)
abstract class DecaLoveDatabase : RoomDatabase() {
    abstract fun games(): GameDao
    abstract fun steps(): StoryStepDao
    abstract fun history(): HistoryDao
    abstract fun readSteps(): ReadStepDao
    abstract fun snapshots(): SnapshotDao
    abstract fun pendingSubmissions(): PendingSubmissionDao
    abstract fun worlds(): WorldCacheDao
}