package farm.farmtwin.app.ui

import androidx.compose.runtime.Composable
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import farm.farmtwin.app.AppContainer

object Routes {
    const val HOME = "home"
    const val SETUP = "setup"
    const val PERMISSIONS = "permissions"
    const val SYNC = "sync"
    const val WALKS = "walks"
    const val WALK = "walk/{id}"
    const val FARM = "farm"
    const val PLANS = "plans"
    const val PLAN = "plan/{id}"
    const val SECTION = "section/{plan}/{id}"
    const val QUEUE = "queue"

    fun walk(id: String) = "walk/$id"
    fun plan(id: String) = "plan/$id"
    fun section(plan: String, id: String) = "section/$plan/$id"
}

/** One activity, one navigation graph (design D9 of android-tracking-app, D6 of this change). */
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
                openWalk = { nav.navigate(Routes.walk(it)) },
                openWalks = { nav.navigate(Routes.WALKS) },
                openFarm = { nav.navigate(Routes.FARM) },
                openPlans = { nav.navigate(Routes.PLANS) },
                openQueue = { nav.navigate(Routes.QUEUE) },
            )
        }
        composable(Routes.SETUP) { SetupScreen(container, onBack = { nav.popBackStack() }) }
        composable(Routes.PERMISSIONS) { PermissionsScreen(onBack = { nav.popBackStack() }) }
        composable(Routes.SYNC) { SyncDetailsScreen(container, onBack = { nav.popBackStack() }) }
        composable(Routes.WALKS) {
            WalksScreen(
                container = container,
                openWalk = { nav.navigate(Routes.walk(it)) },
                openSetup = { nav.navigate(Routes.SETUP) },
                onBack = { nav.popBackStack() },
            )
        }
        composable(Routes.FARM) { FarmScreen(container, onBack = { nav.popBackStack() }) }
        composable(Routes.QUEUE) { QueueScreen(container, onBack = { nav.popBackStack() }) }
        composable(Routes.PLANS) {
            PlansScreen(container, openPlan = { nav.navigate(Routes.plan(it)) }, onBack = { nav.popBackStack() })
        }
        composable(Routes.PLAN, arguments = listOf(navArgument("id") { type = NavType.StringType })) { e ->
            PlanScreen(
                container = container,
                planId = e.arguments?.getString("id").orEmpty(),
                openSection = { p, s -> nav.navigate(Routes.section(p, s)) },
                openPlan = { nav.navigate(Routes.plan(it)) },
                onBack = { nav.popBackStack() },
            )
        }
        composable(
            Routes.SECTION,
            arguments = listOf(navArgument("plan") { type = NavType.StringType }, navArgument("id") { type = NavType.StringType }),
        ) { e ->
            SectionScreen(
                container = container,
                planId = e.arguments?.getString("plan").orEmpty(),
                sectionId = e.arguments?.getString("id").orEmpty(),
                onBack = { nav.popBackStack() },
            )
        }
        composable(Routes.WALK, arguments = listOf(navArgument("id") { type = NavType.StringType })) { entry ->
            WalkScreen(
                container = container,
                walkId = entry.arguments?.getString("id").orEmpty(),
                onBack = { nav.popBackStack() },
                startNew = {
                    nav.navigate(Routes.WALKS) { popUpTo(Routes.HOME) }
                },
            )
        }
    }
}
