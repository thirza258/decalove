package com.decalove.app.di

import android.content.Context
import androidx.room.Room
import com.decalove.app.core.database.DecaLoveDatabase
import com.decalove.app.core.database.GameDao
import com.decalove.app.core.database.HistoryDao
import com.decalove.app.core.database.PendingSubmissionDao
import com.decalove.app.core.database.ReadStepDao
import com.decalove.app.core.database.SnapshotDao
import com.decalove.app.core.database.StoryStepDao
import com.decalove.app.core.database.WorldCacheDao
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
object DatabaseModule {
    @Provides
    @Singleton
    fun database(@ApplicationContext context: Context): DecaLoveDatabase =
        Room.databaseBuilder(context, DecaLoveDatabase::class.java, "decalove.db")
            .setJournalMode(androidx.room.RoomDatabase.JournalMode.WRITE_AHEAD_LOGGING)
            .build()

    @Provides fun games(db: DecaLoveDatabase): GameDao = db.games()
    @Provides fun steps(db: DecaLoveDatabase): StoryStepDao = db.steps()
    @Provides fun history(db: DecaLoveDatabase): HistoryDao = db.history()
    @Provides fun reads(db: DecaLoveDatabase): ReadStepDao = db.readSteps()
    @Provides fun snapshots(db: DecaLoveDatabase): SnapshotDao = db.snapshots()
    @Provides fun pending(db: DecaLoveDatabase): PendingSubmissionDao = db.pendingSubmissions()
    @Provides fun worlds(db: DecaLoveDatabase): WorldCacheDao = db.worlds()
}