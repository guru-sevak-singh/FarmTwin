package farm.farmtwin.app.data

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase

@Database(entities = [PointEntity::class], version = 1, exportSchema = true)
abstract class FarmTwinDatabase : RoomDatabase() {
    abstract fun pointDao(): PointDao

    companion object {
        const val NAME = "farmtwin.db"

        /** WAL journal mode is Room's default: each fix commits in its own small transaction. */
        fun open(context: Context, name: String = NAME): FarmTwinDatabase =
            Room.databaseBuilder(context.applicationContext, FarmTwinDatabase::class.java, name)
                .build()
    }
}
