package farm.farmtwin.app.data

import androidx.room.ColumnInfo
import androidx.room.Dao
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

/**
 * A boundary walk (design D2): its points are ordinary points tagged with [id].
 * ACTIVE → WAITING → FINISHED, or REFUSED (422), FAILED (other 4xx, nothing countable) or
 * ABANDONED (the farmer). [resultJson] and [errorJson] are the server's answers, stored as is.
 */
@Entity(tableName = "walk")
data class WalkEntity(
    @PrimaryKey val id: String,
    @ColumnInfo(name = "started_at_ms") val startedAtMs: Long,
    @ColumnInfo(name = "finished_at_ms") val finishedAtMs: Long? = null,
    /** Fixed by "Finish walk": the walk's points on the phone at that moment. */
    @ColumnInfo(name = "point_count") val pointCount: Int? = null,
    val state: String = STATE_ACTIVE,
    @ColumnInfo(name = "result_json") val resultJson: String? = null,
    @ColumnInfo(name = "error_json") val errorJson: String? = null,
    /** What the walk became (farm boundary, section), once that edit is done. */
    @ColumnInfo(name = "used_for") val usedFor: String? = null,
    /** The walk switched recording on, so finishing it switches recording off again (design D1). */
    @ColumnInfo(name = "started_recording") val startedRecording: Boolean = false,
) {
    companion object {
        const val STATE_ACTIVE = "ACTIVE"
        const val STATE_WAITING = "WAITING"
        const val STATE_FINISHED = "FINISHED"
        const val STATE_REFUSED = "REFUSED"
        const val STATE_FAILED = "FAILED"
        const val STATE_ABANDONED = "ABANDONED"
    }
}

/** A walk with its points counted on the phone, for the walk list and screens. */
data class WalkWithCounts(
    val id: String,
    @ColumnInfo(name = "started_at_ms") val startedAtMs: Long,
    @ColumnInfo(name = "finished_at_ms") val finishedAtMs: Long?,
    @ColumnInfo(name = "point_count") val pointCount: Int?,
    val state: String,
    @ColumnInfo(name = "result_json") val resultJson: String?,
    @ColumnInfo(name = "error_json") val errorJson: String?,
    @ColumnInfo(name = "used_for") val usedFor: String?,
    /** Walk points stored on the phone now. */
    val points: Int,
    /** Walk points not yet confirmed by the server. */
    val unsent: Int,
)

/** A point of a walk, for drawing its path. */
data class PathPoint(val lat: Double, val lon: Double, @ColumnInfo(name = "accuracy_m") val accuracyM: Double?)

@Dao
interface WalkDao {
    @Insert(onConflict = OnConflictStrategy.ABORT)
    suspend fun insert(walk: WalkEntity)

    @Query("SELECT * FROM walk WHERE id = :id")
    suspend fun get(id: String): WalkEntity?

    /** Blocking: read once by the GPS thread after a restart. */
    @Query("SELECT id FROM walk WHERE state = 'ACTIVE' LIMIT 1")
    fun activeIdBlocking(): String?

    @Query("SELECT * FROM walk WHERE state = 'ACTIVE' LIMIT 1")
    suspend fun active(): WalkEntity?

    @Query("SELECT * FROM walk WHERE state = 'WAITING' ORDER BY finished_at_ms, id")
    suspend fun waiting(): List<WalkEntity>

    @Query("UPDATE walk SET state = 'WAITING', finished_at_ms = :at, point_count = :count WHERE id = :id AND state = 'ACTIVE'")
    suspend fun markWaiting(id: String, at: Long, count: Int): Int

    @Query("UPDATE walk SET state = :state, result_json = :result, error_json = :error WHERE id = :id AND state = 'WAITING'")
    suspend fun settle(id: String, state: String, result: String?, error: String?): Int

    @Query("UPDATE walk SET state = 'ABANDONED', finished_at_ms = COALESCE(finished_at_ms, :at) WHERE id = :id AND state IN ('ACTIVE', 'WAITING')")
    suspend fun abandon(id: String, at: Long): Int

    /** Adds a use to the walk's list ("farm boundary, section"), once each. */
    @Query(
        "UPDATE walk SET used_for = CASE WHEN used_for IS NULL THEN :usedFor " +
            "WHEN ', ' || used_for || ', ' LIKE '%, ' || :usedFor || ', %' THEN used_for " +
            "ELSE used_for || ', ' || :usedFor END WHERE id = :id"
    )
    suspend fun setUsedFor(id: String, usedFor: String)

    @Query("SELECT COUNT(*) FROM point WHERE walk_id = :id")
    suspend fun pointCount(id: String): Int

    @Query("SELECT COUNT(*) FROM point WHERE walk_id = :id AND state = 'UNSENT'")
    suspend fun unsentCount(id: String): Int

    /** The server never stores rejected points, so they are left out of point_count (D2). */
    @Query("SELECT COUNT(*) FROM point WHERE walk_id = :id AND state != 'REJECTED'")
    suspend fun countableCount(id: String): Int

    @Query(
        """SELECT w.id, w.started_at_ms, w.finished_at_ms, w.point_count, w.state, w.result_json,
                  w.error_json, w.used_for,
                  (SELECT COUNT(*) FROM point p WHERE p.walk_id = w.id) AS points,
                  (SELECT COUNT(*) FROM point p WHERE p.walk_id = w.id AND p.state = 'UNSENT') AS unsent
           FROM walk w ORDER BY w.started_at_ms DESC, w.id""",
    )
    fun all(): Flow<List<WalkWithCounts>>

    // same query, read once
    @Query(
        """SELECT w.id, w.started_at_ms, w.finished_at_ms, w.point_count, w.state, w.result_json,
                  w.error_json, w.used_for,
                  (SELECT COUNT(*) FROM point p WHERE p.walk_id = w.id) AS points,
                  (SELECT COUNT(*) FROM point p WHERE p.walk_id = w.id AND p.state = 'UNSENT') AS unsent
           FROM walk w ORDER BY w.started_at_ms DESC, w.id""",
    )
    suspend fun allNow(): List<WalkWithCounts>

    @Query(
        """SELECT w.id, w.started_at_ms, w.finished_at_ms, w.point_count, w.state, w.result_json,
                  w.error_json, w.used_for,
                  (SELECT COUNT(*) FROM point p WHERE p.walk_id = w.id) AS points,
                  (SELECT COUNT(*) FROM point p WHERE p.walk_id = w.id AND p.state = 'UNSENT') AS unsent
           FROM walk w WHERE w.id = :id""",
    )
    fun observe(id: String): Flow<WalkWithCounts?>

    @Query("SELECT lat, lon, accuracy_m FROM point WHERE walk_id = :id ORDER BY recorded_at_ms, id")
    fun path(id: String): Flow<List<PathPoint>>
}
