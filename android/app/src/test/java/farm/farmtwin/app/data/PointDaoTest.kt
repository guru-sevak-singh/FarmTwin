package farm.farmtwin.app.data

import android.database.sqlite.SQLiteConstraintException
import org.robolectric.RobolectricTestRunner
import farm.farmtwin.app.TestEnv
import farm.farmtwin.app.recording.Retention
import farm.farmtwin.app.testPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.TimeUnit

/** Design D4 and spec phone-gps-recording: saved first, never changed, kept until confirmed. */
@RunWith(RobolectricTestRunner::class)
class PointDaoTest {
    private val context = TestEnv.context()

    @Test
    fun pointsSurviveReopeningTheDatabase() = runBlocking<Unit> {
        val name = "reopen-test.db"
        context.deleteDatabase(name)
        val points = (0 until 1000).map { testPoint(it) }
        FarmTwinDatabase.open(context, name).apply {
            withContext(Dispatchers.IO) { points.forEach { pointDao().insert(it) } } // one transaction per fix, like recording
            pointDao().markSynced(points.take(600).map { it.id }, at = 1L)
            close() // the app is killed
        }
        val reopened = FarmTwinDatabase.open(context, name)
        val dao = reopened.pointDao()
        assertEquals(1000, dao.countAll())
        assertEquals(400, dao.unsentCountNow())
        assertEquals(points[600], dao.oldestUnsent(1).single()) // every raw value as recorded
        reopened.close()
        context.deleteDatabase(name)
    }

    @Test
    fun onlySyncColumnsChange() = runBlocking<Unit> {
        val db = TestEnv.inMemoryDb()
        val dao = db.pointDao()
        val a = testPoint(1)
        val b = testPoint(2)
        val c = testPoint(3)
        listOf(a, b, c).forEach(dao::insert)

        assertEquals(1, dao.markSynced(listOf(a.id), at = 42L))
        assertEquals(1, dao.markRejected(b.id, "lat_out_of_range"))
        assertEquals(1, dao.markConflict(listOf(c.id), "conflict"))
        // a point that already has an answer is not changed again
        assertEquals(0, dao.markRejected(a.id, "late"))

        fun raw(p: PointEntity) = p.copy(state = PointEntity.STATE_UNSENT, reason = null, syncedAtMs = null)
        assertEquals(a, raw(dao.get(a.id)!!))
        assertEquals(b, raw(dao.get(b.id)!!))
        assertEquals(c, raw(dao.get(c.id)!!))
        assertEquals(PointEntity.STATE_SYNCED, dao.get(a.id)!!.state)
        assertEquals(42L, dao.get(a.id)!!.syncedAtMs)
        assertEquals("lat_out_of_range", dao.get(b.id)!!.reason)
        assertEquals(PointEntity.STATE_CONFLICT, dao.get(c.id)!!.state)
        db.close()
    }

    @Test
    fun aRepeatedIdNeverReplacesAPoint() {
        val db = TestEnv.inMemoryDb()
        val dao = db.pointDao()
        val a = testPoint(1)
        dao.insert(a)
        try {
            dao.insert(a.copy(lat = 0.0))
            fail("insert of an existing id must fail")
        } catch (_: SQLiteConstraintException) {
        }
        assertEquals(a.lat, runBlocking { dao.get(a.id)!!.lat }, 0.0)
        db.close()
    }

    @Test
    fun cleanUpNeverDeletesUnsentPoints() = runBlocking<Unit> {
        val db = TestEnv.inMemoryDb()
        val dao = db.pointDao()
        val day = TimeUnit.DAYS.toMillis(1)
        val now = 1_800_000_000_000L
        // the phone has been offline for 45 days: every point is unsent
        val offline = (0 until 45).map { testPoint(0, startMs = now - it * day - 1000) }
        offline.forEach(dao::insert)
        assertEquals(0, Retention.cleanUp(dao, now))
        assertEquals(45, dao.countAll())

        // synced points: kept for 30 days after they were recorded, then deleted
        val oldSynced = testPoint(0, startMs = now - 31 * day)
        val newSynced = testPoint(0, startMs = now - 29 * day)
        val oldRejected = testPoint(0, startMs = now - 60 * day)
        val oldConflict = testPoint(0, startMs = now - 60 * day)
        listOf(oldSynced, newSynced, oldRejected, oldConflict).forEach(dao::insert)
        dao.markSynced(listOf(oldSynced.id, newSynced.id), at = now)
        dao.markRejected(oldRejected.id, "lat_out_of_range")
        dao.markConflict(listOf(oldConflict.id), "conflict")

        assertEquals(1, Retention.cleanUp(dao, now))
        assertNull(dao.get(oldSynced.id))
        assertNotNull(dao.get(newSynced.id))
        assertNotNull(dao.get(oldRejected.id))
        assertNotNull(dao.get(oldConflict.id))
        assertEquals(45, dao.unsentCountNow())
        db.close()
    }
}
