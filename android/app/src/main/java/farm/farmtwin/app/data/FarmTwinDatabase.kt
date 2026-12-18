package farm.farmtwin.app.data

import android.content.Context
import androidx.room.AutoMigration
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase

/**
 * Version 1: points (android-tracking-app). Version 2 adds the `walk`, `outbox` and `cache` tables
 * (android-walks-planning, Migration Plan); the point table is unchanged, so every stored
 * point survives the update.
 */
@Database(
    entities = [PointEntity::class, WalkEntity::class, OutboxEntity::class, CacheEntity::class],
    version = 2,
    exportSchema = true,
    autoMigrations = [AutoMigration(from = 1, to = 2)],
)
abstract class FarmTwinDatabase : RoomDatabase() {
    abstract fun pointDao(): PointDao
    abstract fun walkDao(): WalkDao
    abstract fun outboxDao(): OutboxDao
    abstract fun cacheDao(): CacheDao

    companion object {
        const val NAME = "farmtwin.db"

        /** WAL journal mode is Room's default: each fix commits in its own small transaction. */
        fun open(context: Context, name: String = NAME): FarmTwinDatabase =
            Room.databaseBuilder(context.applicationContext, FarmTwinDatabase::class.java, name)
                .build()
    }
}
