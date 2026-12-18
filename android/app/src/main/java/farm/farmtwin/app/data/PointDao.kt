package farm.farmtwin.app.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

/**
 * Points are inserted once and never replaced (ABORT on a repeated id). The only updates
 * touch the sync columns (state, reason, synced_at_ms): recorded points never change.
 */
@Dao
interface PointDao {
    /** Blocking: called from the location thread, one fix per transaction. */
    @Insert(onConflict = OnConflictStrategy.ABORT)
    fun insert(point: PointEntity)

    @Insert(onConflict = OnConflictStrategy.ABORT)
    suspend fun insertAll(points: List<PointEntity>)

    @Query("SELECT * FROM point WHERE id = :id")
    suspend fun get(id: String): PointEntity?

    @Query("SELECT * FROM point WHERE id IN (:ids) AND state = 'UNSENT' ORDER BY recorded_at_ms, id")
    suspend fun unsentByIds(ids: List<String>): List<PointEntity>

    @Query("SELECT * FROM point WHERE state = 'UNSENT' ORDER BY recorded_at_ms, id LIMIT :limit")
    suspend fun oldestUnsent(limit: Int): List<PointEntity>

    @Query("UPDATE point SET state = 'SYNCED', reason = NULL, synced_at_ms = :at WHERE id IN (:ids) AND state = 'UNSENT'")
    suspend fun markSynced(ids: List<String>, at: Long): Int

    @Query("UPDATE point SET state = 'REJECTED', reason = :reason WHERE id = :id AND state = 'UNSENT'")
    suspend fun markRejected(id: String, reason: String): Int

    @Query("UPDATE point SET state = 'CONFLICT', reason = :reason WHERE id IN (:ids) AND state = 'UNSENT'")
    suspend fun markConflict(ids: List<String>, reason: String): Int

    /**
     * Local retention: only points the server confirmed, recorded before [cutoffMs], and not
     * points of a walk still to be finished on the server (design D1).
     */
    @Query(
        """DELETE FROM point WHERE state = 'SYNCED' AND recorded_at_ms < :cutoffMs
           AND (walk_id IS NULL OR walk_id NOT IN (SELECT id FROM walk WHERE state IN ('ACTIVE', 'WAITING')))""",
    )
    suspend fun deleteSyncedRecordedBefore(cutoffMs: Long): Int

    @Query("SELECT COUNT(*) FROM point WHERE state = 'UNSENT'")
    fun unsentCount(): Flow<Int>

    @Query("SELECT COUNT(*) FROM point WHERE state = 'UNSENT'")
    suspend fun unsentCountNow(): Int

    @Query("SELECT COUNT(*) FROM point WHERE recorded_at_ms >= :sinceMs")
    fun countRecordedSince(sinceMs: Long): Flow<Int>

    @Query("SELECT * FROM point WHERE state IN ('REJECTED', 'CONFLICT') ORDER BY recorded_at_ms")
    fun problemPoints(): Flow<List<PointEntity>>

    @Query("SELECT COUNT(*) FROM point")
    suspend fun countAll(): Int
}
