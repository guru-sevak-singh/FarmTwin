package farm.farmtwin.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.lifecycleScope
import farm.farmtwin.app.ui.FarmTwinNavHost
import farm.farmtwin.app.ui.FarmTwinTheme
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val container = (application as FarmTwinApp).container
        if (savedInstanceState == null) {
            lifecycleScope.launch {
                // Paused uploads resume at the next app start (spec phone-point-sync).
                container.settings.resumeUploads()
                container.recording.resumeIfWanted("app opened")
            }
        }
        setContent { FarmTwinTheme { FarmTwinNavHost(container) } }
    }
}
