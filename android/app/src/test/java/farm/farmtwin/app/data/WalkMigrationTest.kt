package farm.farmtwin.app.data

import android.database.sqlite.SQLiteDatabase
import androidx.room.Room
import farm.farmtwin.app.TestEnv
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.io.File

/**
 * Task 1.1: installing this version over android-tracking-app keeps every stored point.
 * The version-1 database is built from Room's exported layout (schemas/…/1.json, exactly what
 * the old app created); opening it with the current app runs the 1 → 2 migration, and Room
 * checks the result against the version-2 layout.
 */
@RunWith(RobolectricTestRunner::class)
class WalkMigrationTest {
    private val name = "migration-test.db"

    private fun createVersion1(file: File) {
        val schema = Json.parseToJsonElement(
            File("schemas/farm.farmtwin.app.data.FarmTwinDatabase/1.json").readText(),
        ).jsonObject["database"]!!.jsonObject
        val db = SQLiteDatabase.openOrCreateDatabase(file, null)
        try {
            for (e in schema["entities"]!!.jsonArray) {
                val entity = e.jsonObject
                val table = entity["tableName"]!!.jsonPrimitive.content
                db.execSQL(entity["createSql"]!!.jsonPrimitive.content.replace("\${TABLE_NAME}", table))
                entity["indices"]?.jsonArray?.forEach { i ->
                    db.execSQL(i.jsonObject["createSql"]!!.jsonPrimitive.content.replace("\${TABLE_NAME}", table))
                }
            }
            schema["setupQueries"]!!.jsonArray.forEach { db.execSQL(it.jsonPrimitive.content) }
            db.version = 1
            db.execSQL(
                """INSERT INTO point (id, recorded_at_ms, lat, lon, accuracy_m, provider, elapsed_realtime_ns, state)
                   VALUES ('p1', 1796000000000, 30.7, 76.7, 3.9, 'gps', 0, 'UNSENT'),
                          ('p2', 1796000001000, 30.8, 76.8, NULL, 'gps', 0, 'SYNCED')""",
            )
        } finally {
            db.close()
        }
    }

    @Test
    fun pointsSurviveTheUpdateToVersion2() = runBlocking<Unit> {
        val context = TestEnv.context()
        val file = context.getDatabasePath(name).apply { parentFile!!.mkdirs() }
        createVersion1(file)

        val db = Room.databaseBuilder(context, FarmTwinDatabase::class.java, name)
            .allowMainThreadQueries()
            .build()
        try {
            assertEquals(2, db.pointDao().countAll())
            val p1 = db.pointDao().get("p1")!!
            assertEquals(30.7, p1.lat, 0.0)
            assertEquals(3.9, p1.accuracyM!!, 0.0)
            assertEquals(PointEntity.STATE_UNSENT, p1.state)
            assertNull(p1.walkId)
            assertEquals(PointEntity.STATE_SYNCED, db.pointDao().get("p2")!!.state)
            assertNull(db.walkDao().active()) // the new table is there, and empty
            assertEquals(2, db.openHelper.readableDatabase.version)
        } finally {
            db.close()
        }
    }
}
