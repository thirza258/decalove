package com.decalove.app.core.database

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Upsert
import kotlinx.coroutines.flow.Flow

@Dao
interface GameDao {
    @Query("SELECT * FROM game_summaries ORDER BY lastPlayedAt DESC, cachedAt DESC")
    fun observeAll(): Flow<List<GameSummaryEntity>>

    @Query("SELECT * FROM game_summaries WHERE gameId = :gameId")
    suspend fun get(gameId: String): GameSummaryEntity?

    @Query("SELECT * FROM game_summaries WHERE ended = 0 ORDER BY lastPlayedAt DESC LIMIT 1")
    suspend fun latestUnfinished(): GameSummaryEntity?

    @Query("SELECT * FROM game_summaries ORDER BY lastPlayedAt DESC LIMIT 1")
    suspend fun latest(): GameSummaryEntity?

    @Upsert
    suspend fun upsert(summary: GameSummaryEntity)

    @Query(
        "UPDATE game_summaries SET lastReadIndex = :index, " +
            "stage = :stage, preview = :preview, lastPlayedAt = :playedAt, cachedAt = :now " +
            "WHERE gameId = :gameId",
    )
    suspend fun recordPresented(
        gameId: String,
        index: Int,
        stage: String,
        preview: String,
        playedAt: Long,
        now: Long,
    )

    @Query("DELETE FROM game_summaries WHERE gameId = :gameId")
    suspend fun delete(gameId: String)

    @Query("DELETE FROM game_summaries")
    suspend fun deleteAll()
}

@Dao
interface StoryStepDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insertAll(steps: List<StoryStepEntity>)

    @Query("SELECT * FROM story_steps WHERE gameId = :gameId ORDER BY stepIndex ASC")
    suspend fun all(gameId: String): List<StoryStepEntity>

    @Query("SELECT * FROM story_steps WHERE gameId = :gameId AND stepIndex > :afterIndex ORDER BY stepIndex ASC")
    suspend fun after(gameId: String, afterIndex: Int): List<StoryStepEntity>

    @Query("SELECT * FROM story_steps WHERE gameId = :gameId AND stepIndex = :index LIMIT 1")
    suspend fun at(gameId: String, index: Int): StoryStepEntity?

    @Query("SELECT MAX(stepIndex) FROM story_steps WHERE gameId = :gameId")
    suspend fun maxIndex(gameId: String): Int?

    @Query("DELETE FROM story_steps WHERE cachedAt < :cutoff")
    suspend fun pruneBefore(cutoff: Long)

    @Query("DELETE FROM story_steps WHERE gameId = :gameId")
    suspend fun deleteForGame(gameId: String)
}

@Dao
interface HistoryDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insertAll(entries: List<HistoryEntryEntity>)

    @Query("SELECT * FROM history_entries WHERE gameId = :gameId ORDER BY stepIndex ASC, createdAt ASC LIMIT :limit")
    suspend fun recent(gameId: String, limit: Int = 120): List<HistoryEntryEntity>

    @Query("DELETE FROM history_entries WHERE createdAt < :cutoff")
    suspend fun pruneBefore(cutoff: Long)

    @Query("DELETE FROM history_entries WHERE gameId = :gameId")
    suspend fun deleteForGame(gameId: String)
}

@Dao
interface ReadStepDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun mark(entity: ReadStepEntity)

    @Query("SELECT EXISTS(SELECT 1 FROM read_steps WHERE gameId = :gameId AND stepId = :stepId)")
    suspend fun isRead(gameId: String, stepId: String): Boolean

    @Query("SELECT stepId FROM read_steps WHERE gameId = :gameId")
    suspend fun allFor(gameId: String): List<String>

    @Query("DELETE FROM read_steps WHERE readAt < :cutoff")
    suspend fun pruneBefore(cutoff: Long)

    @Query("DELETE FROM read_steps WHERE gameId = :gameId")
    suspend fun deleteForGame(gameId: String)
}

@Dao
interface SnapshotDao {
    @Upsert
    suspend fun upsert(snapshot: GameSnapshotEntity)

    @Query("SELECT * FROM game_snapshots WHERE gameId = :gameId")
    suspend fun get(gameId: String): GameSnapshotEntity?

    @Query("SELECT * FROM game_snapshots ORDER BY savedAt DESC LIMIT 1")
    suspend fun latest(): GameSnapshotEntity?

    @Query("DELETE FROM game_snapshots WHERE gameId = :gameId")
    suspend fun delete(gameId: String)
}

@Dao
interface PendingSubmissionDao {
    @Upsert
    suspend fun upsert(pending: PendingSubmissionEntity)

    @Query("SELECT * FROM pending_submissions WHERE gameId = :gameId ORDER BY createdAt DESC LIMIT 1")
    suspend fun latestFor(gameId: String): PendingSubmissionEntity?

    @Query("SELECT * FROM pending_submissions ORDER BY createdAt DESC LIMIT 1")
    suspend fun latest(): PendingSubmissionEntity?

    @Query("DELETE FROM pending_submissions WHERE requestId = :requestId")
    suspend fun delete(requestId: String)

    @Query("DELETE FROM pending_submissions WHERE gameId = :gameId")
    suspend fun deleteForGame(gameId: String)
}

@Dao
interface WorldCacheDao {
    @Upsert
    suspend fun upsert(world: WorldCacheEntity)

    @Query("SELECT * FROM world_cache ORDER BY cachedAt DESC LIMIT 1")
    suspend fun latest(): WorldCacheEntity?

    @Query("DELETE FROM world_cache")
    suspend fun clear()
}