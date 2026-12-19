package farm.farmtwin.app.data

import androidx.room.ColumnInfo
import androidx.room.Dao
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.PrimaryKey
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

/**
 * One planning edit made by the farmer, kept until the server has taken it (spec
 * phone-planning, design D3). The body is fixed when it is saved, so a retry always sends
 * the same ID and content.
 */
@Entity(tableName = "outbox")
data class OutboxEntity(
    /** Order the edits were made in. */
    @PrimaryKey(autoGenerate = true) val seq: Long = 0,
    /** What kind of edit this is, see the KIND_* constants. */
    val kind: String,
    /** The client UUID sent as `id`, if the endpoint has one. */
    @ColumnInfo(name = "op_id") val opId: String?,
    val method: String,
    val path: String,
    @ColumnInfo(name = "body_json") val bodyJson: String?,
    /** IDs it refers to (plans, sections, events, walks), comma-separated. */
    val needs: String = "",
    /** The ID this edit makes on the server, if any. */
    val creates: String? = null,
    /** The plan, section or farm the edit belongs to, so screens can show it in place. */
    val target: String? = null,
    val state: String = STATE_WAITING,
    @ColumnInfo(name = "last_error_json") val lastErrorJson: String? = null,
    @ColumnInfo(name = "created_at_ms") val createdAtMs: Long,
    @ColumnInfo(name = "done_at_ms") val doneAtMs: Long? = null,
) {
    fun needIds(): List<String> = needs.split(',').filter { it.isNotBlank() }

    companion object {
        const val STATE_WAITING = "WAITING"
        const val STATE_DONE = "DONE"
        const val STATE_REFUSED = "REFUSED"
        const val STATE_BLOCKED = "BLOCKED"
        const val STATE_DISCARDED = "DISCARDED"

        const val KIND_FARM = "farm"
        const val KIND_FARM_BOUNDARY = "farm_boundary"
        const val KIND_PLAN_CREATE = "plan_create"
        const val KIND_PLAN_COPY = "plan_copy"
        const val KIND_PLAN_EDIT = "plan_edit"
        const val KIND_SECTION_ADD = "section_add"
        const val KIND_SECTION_EDIT = "section_edit"
        const val KIND_SECTION_BOUNDARY = "section_boundary"
        const val KIND_SECTION_REMOVE = "section_remove"
        const val KIND_EVENT = "event"
    }
}

@Dao
interface OutboxDao {
    @Insert
    suspend fun insert(row: OutboxEntity): Long

    @Query("SELECT * FROM outbox WHERE seq = :seq")
    suspend fun get(seq: Long): OutboxEntity?

    @Query("SELECT * FROM outbox WHERE state = 'WAITING' ORDER BY seq")
    suspend fun waiting(): List<OutboxEntity>

    /** Every row that makes [id], newest state first is not needed: callers look at all. */
    @Query("SELECT * FROM outbox WHERE creates = :id")
    suspend fun creating(id: String): List<OutboxEntity>

    @Query("SELECT * FROM outbox WHERE state != 'DONE' AND state != 'DISCARDED' ORDER BY seq")
    suspend fun open(): List<OutboxEntity>

    @Query("SELECT * FROM outbox WHERE state != 'DONE' AND state != 'DISCARDED' ORDER BY seq")
    fun openFlow(): Flow<List<OutboxEntity>>

    @Query("SELECT COUNT(*) FROM outbox WHERE state = 'WAITING'")
    suspend fun waitingCount(): Int

    @Query("SELECT COUNT(*) FROM outbox WHERE state = 'WAITING'")
    fun waitingCountFlow(): Flow<Int>

    @Query("SELECT COUNT(*) FROM outbox WHERE state = 'REFUSED' OR state = 'BLOCKED'")
    fun problemCountFlow(): Flow<Int>

    @Query("UPDATE outbox SET state = 'DONE', last_error_json = NULL, done_at_ms = :at WHERE seq = :seq")
    suspend fun markDone(seq: Long, at: Long)

    @Query("UPDATE outbox SET state = :state, last_error_json = :error WHERE seq = :seq AND state = 'WAITING'")
    suspend fun settle(seq: Long, state: String, error: String?)

    @Query("UPDATE outbox SET state = 'DISCARDED' WHERE seq IN (:seqs) AND state != 'DONE'")
    suspend fun discard(seqs: List<Long>)

    /** Done edits are kept a while so a screen can still show them; this clears old ones. */
    @Query("DELETE FROM outbox WHERE (state = 'DONE' OR state = 'DISCARDED') AND created_at_ms < :before")
    suspend fun deleteSettledBefore(before: Long): Int
}

/** A server answer stored for offline viewing (design D4), with the time it was read. */
@Entity(tableName = "cache")
data class CacheEntity(
    @PrimaryKey val key: String,
    val json: String,
    @ColumnInfo(name = "fetched_at_ms") val fetchedAtMs: Long,
)

@Dao
interface CacheDao {
    @Query("SELECT * FROM cache WHERE `key` = :key")
    suspend fun get(key: String): CacheEntity?

    @Query("SELECT * FROM cache WHERE `key` = :key")
    fun observe(key: String): Flow<CacheEntity?>

    @Query("SELECT `key` FROM cache WHERE `key` LIKE :prefix || '%'")
    suspend fun keysWithPrefix(prefix: String): List<String>

    @androidx.room.Upsert
    suspend fun put(row: CacheEntity)

    @Query("DELETE FROM cache WHERE `key` = :key")
    suspend fun delete(key: String)
}
