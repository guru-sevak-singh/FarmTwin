package farm.farmtwin.app.ui

import androidx.compose.runtime.Composable
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import farm.farmtwin.app.AppContainer

object Routes {
    const val HOME = "home"
    const val SETUP = "setup"
    const val PERMISSIONS = "permissions"
    const val SYNC = "sync"
}

/** One activity, one navigation graph (design D9); the next change adds its screens here. */
@Composable
fun FarmTwinNavHost(container: AppContainer) {
    val nav = rememberNavController()
    NavHost(navController = nav, startDestination = Routes.HOME) {
        composable(Routes.HOME) {
            HomeScreen(
                container = container,
                openSetup = { nav.navigate(Routes.SETUP) },
                openPermissions = { nav.navigate(Routes.PERMISSIONS) },
                openSyncDetails = { nav.navigate(Routes.SYNC) },
            )
        }
        composable(Routes.SETUP) { SetupScreen(container, onBack = { nav.popBackStack() }) }
        composable(Routes.PERMISSIONS) { PermissionsScreen(onBack = { nav.popBackStack() }) }
        composable(Routes.SYNC) { SyncDetailsScreen(container, onBack = { nav.popBackStack() }) }
    }
}
