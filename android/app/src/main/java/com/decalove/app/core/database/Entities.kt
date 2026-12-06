package com.decalove.app.core.database

import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index

@Entity(tableName = "game_summaries")
data class GameSummaryEntity(
    @androidx.room.PrimaryKey val gameId: String,
    val worldId: String = "",
    val worldTitle: String = "DecaLove",
    val playerName: String = "You",
    val location: String = "",
    val arc: String = "prologue",
    val currentStepIndex: Int = -1,
    val totalSteps: Int = 0,
    val queueDepth: Int = 0,
    val awaitingPlayer: Boolean = false,
    val ended: Boolean = false,
    val updatedAt: Long = 0L,
    val lastPlayedAt: Long = 0L,
    /** Last server step index this device has SHOWN. Not the same as the server cursor. */
    val lastReadIndex: Int = -1,
    val stage: String = "opening",
    val preview: String = "",
    val cachedAt: Long = System.currentTimeMillis(),
)

@Entity(
    tableName = "game_snapshots",
    foreignKeys = [
        ForeignKey(
            entity = GameSummaryEntity::class,
            parentColumns = ["gameId"],
            childColumns = ["gameId"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
)
data class GameSnapshotEntity(
    @androidx.room.PrimaryKey val gameId: String,
    val payload: String,
    val savedAt: Long = System.currentTimeMillis(),
)

@Entity(
    tableName = "story_steps",
    primaryKeys = ["gameId", "stepIndex"],
    foreignKeys = [
        ForeignKey(
            entity = GameSummaryEntity::class,
            parentColumns = ["gameId"],
            childColumns = ["gameId"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
    indices = [
        Index(value = ["gameId", "stepId"], unique = true),
        Index(value = ["cachedAt"]),
    ],
)
data class StoryStepEntity(
    val gameId: String,
    val stepIndex: Int,
    val stepId: String,
    val stepJson: String,
    val isBlocking: Boolean,
    val cachedAt: Long = System.currentTimeMillis(),
)

@Entity(
    tableName = "history_entries",
    primaryKeys = ["gameId", "id"],
    foreignKeys = [
        ForeignKey(
            entity = GameSummaryEntity::class,
            parentColumns = ["gameId"],
            childColumns = ["gameId"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
    indices = [Index(value = ["gameId", "stepIndex"])],
)
data class HistoryEntryEntity(
    val gameId: String,
    val id: String,
    val kind: String,
    val speaker: String?,
    val text: String,
    val stepIndex: Int,
    val createdAt: Long = System.currentTimeMillis(),
)

@Entity(
    tableName = "read_steps",
    primaryKeys = ["gameId", "stepId"],
    foreignKeys = [
        ForeignKey(
            entity = GameSummaryEntity::class,
            parentColumns = ["gameId"],
            childColumns = ["gameId"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
    indices = [Index(value = ["readAt"])],
)
data class ReadStepEntity(
    val gameId: String,
    val stepId: String,
    val readAt: Long = System.currentTimeMillis(),
)

@Entity(
    tableName = "pending_submissions",
    foreignKeys = [
        ForeignKey(
            entity = GameSummaryEntity::class,
            parentColumns = ["gameId"],
            childColumns = ["gameId"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
    indices = [Index(value = ["gameId"])],
)
data class PendingSubmissionEntity(
    @androidx.room.PrimaryKey val requestId: String,
    val gameId: String,
    val kind: String,
    val stepId: String?,
    val choiceId: String?,
    val text: String?,
    val source: String,
    val createdAt: Long = System.currentTimeMillis(),
)

@Entity(tableName = "world_cache")
data class WorldCacheEntity(
    @androidx.room.PrimaryKey val id: String,
    val payload: String,
    val cachedAt: Long = System.currentTimeMillis(),
)