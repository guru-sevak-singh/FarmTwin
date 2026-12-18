package farm.farmtwin.app.recording

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import farm.farmtwin.app.FarmTwinApp
import farm.farmtwin.app.sync.SyncWorker
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/**
 * After a restart and the first unlock (BOOT_COMPLETED), resume recording if the farmer had
 * left it on, and send any waiting points (design D3, spec phone-point-sync).
 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return
        val app = context.applicationContext as FarmTwinApp
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                app.container.recording.resumeIfWanted("boot")
                SyncWorker.enqueue(app)
            } finally {
                pending.finish()
            }
        }
    }
}
