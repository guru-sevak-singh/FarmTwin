package farm.farmtwin.app

import android.app.Application
import farm.farmtwin.app.recording.RecordingService
import farm.farmtwin.app.recording.Retention
import farm.farmtwin.app.sync.SyncWorker

class FarmTwinApp : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
        RecordingService.createChannel(this)
        Retention.schedule(this) // recording watchdog (15 min) and 30-day clean-up (daily)
        SyncWorker.enqueue(this) // any points left from before go out when there is a network
    }
}
