package farm.farmtwin.app.ui

import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import farm.farmtwin.app.AppContainer
import farm.farmtwin.app.R
import farm.farmtwin.app.data.PointEntity
import farm.farmtwin.app.data.PointJson

/** Unsent count, last upload, server state, and every rejected or conflicting point with its reason. */
@Composable
fun SyncDetailsScreen(container: AppContainer, onBack: () -> Unit) {
    val home: HomeViewModel = viewModel(factory = HomeViewModel.factory(container))
    val ui by home.ui.collectAsStateWithLifecycle()
    val problems by home.problemList.collectAsStateWithLifecycle()

    ScreenScaffold(title = stringResource(R.string.sync_details_title), onBack = onBack) {
        SectionCard {
            Text(stringResource(R.string.unsent_points, ui.unsent))
            Text(
                ui.settings.lastUploadAtMs?.let { stringResource(R.string.last_upload, localDateTime(it)) }
                    ?: stringResource(R.string.last_upload_never),
            )
            Text(stringResource(R.string.problem_points, ui.rejected, ui.conflicts))
            if (ui.settings.uploadPaused) {
                Text(
                    stringResource(R.string.pause_error, listOfNotNull(ui.settings.pauseErrorCode, ui.settings.pauseMessage).joinToString(": ")),
                    color = MaterialTheme.colorScheme.error,
                )
            }
            OutlinedButton(onClick = { home.syncNow() }) { Text(stringResource(R.string.sync_now)) }
        }
        Text(stringResource(R.string.problem_points_title), style = MaterialTheme.typography.titleMedium)
        Spacer(Modifier.height(8.dp))
        if (problems.isEmpty()) Text(stringResource(R.string.no_problem_points))
        for (p in problems) {
            // recorded time in UTC, as sent to the server, then the reason
            Text(PointJson.formatRecordedAt(p.recordedAtMs), style = MaterialTheme.typography.labelLarge)
            Text(
                if (p.state == PointEntity.STATE_REJECTED) stringResource(R.string.point_rejected, p.reason.orEmpty())
                else stringResource(R.string.point_conflict),
            )
            HorizontalDivider(Modifier.padding(vertical = 8.dp))
        }
    }
}
