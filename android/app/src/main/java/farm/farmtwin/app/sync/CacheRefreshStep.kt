package farm.farmtwin.app.sync

import farm.farmtwin.app.Clock
import farm.farmtwin.app.data.AppSettings
import farm.farmtwin.app.data.CacheEntity
import farm.farmtwin.app.data.FarmTwinDatabase
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.TokenStore
import farm.farmtwin.app.net.ApiClient
import farm.farmtwin.app.net.ApiResult
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.util.concurrent.TimeUnit

/** The keys of the offline cache (design D4). */
object CacheKeys {
    const val FARM = "farm"
    const val FARM_BOUNDARIES = "farm_boundaries"
    const val PLANS = "plans"
    const val PLAN_PREFIX = "plan:"
    const val EVENTS_PREFIX = "events:"

    fun plan(id: String) = PLAN_PREFIX + id
    fun events(sectionId: String) = EVENTS_PREFIX + sectionId

    /** Where each key is read from. */
    fun path(key: String): String = when {
        key == FARM -> "/api/farm"
        key == FARM_BOUNDARIES -> "/api/farm/boundaries"
        key == PLANS -> "/api/plans?include_archived=true"
        key.startsWith(PLAN_PREFIX) -> "/api/plans/" + key.removePrefix(PLAN_PREFIX)
        key.startsWith(EVENTS_PREFIX) -> "/api/sections/" + key.removePrefix(EVENTS_PREFIX) + "/events"
        else -> error("unknown cache key $key")
    }

    /** Stored for a farm that does not exist yet (the server's 404 farm_not_found). */
    const val NO_FARM = """{"no_farm":true}"""
}

/**
 * Reads the farm, its boundaries, the plans, every plan not archived (and any already
 * cached) and the status histories already cached, and stores each answer with its time
 * (design D4). Runs last, after the queue. It never makes a run fail: what it can't read
 * keeps its older copy.
 */
class CacheRefreshStep(
    private val db: FarmTwinDatabase,
    private val api: ApiClient,
    private val tokens: TokenStore,
    private val settings: AppSettings,
    private val clock: Clock,
    /** True when the queue changed something on the server in this run. */
    private val queueChangedServer: () -> Boolean = { false },
) : SyncStep {
    private val cache = db.cacheDao()
    private val json = Json { ignoreUnknownKeys = true }

    override suspend fun run(): StepResult {
        val status = settings.current().adminTokenStatus
        if (status != TokenStatus.OK && status != TokenStatus.UNCHECKED) return StepResult.DONE
        val last = cache.get(CacheKeys.PLANS)?.fetchedAtMs ?: 0
        if (!queueChangedServer() && clock.nowMs() - last < MIN_INTERVAL_MS) return StepResult.DONE
        return refreshAll()
    }

    suspend fun refreshAll(): StepResult {
        val token = tokens.get(TokenKind.ADMIN) ?: return StepResult.DONE
        for (key in listOf(CacheKeys.FARM, CacheKeys.FARM_BOUNDARIES, CacheKeys.PLANS)) {
            if (fetch(token, key) == Fetch.TOKEN_REJECTED) return StepResult.BLOCKED
        }
        val planKeys = (activePlanIds().map(CacheKeys::plan) + cache.keysWithPrefix(CacheKeys.PLAN_PREFIX)).distinct()
        for (key in planKeys + cache.keysWithPrefix(CacheKeys.EVENTS_PREFIX)) {
            if (fetch(token, key) == Fetch.TOKEN_REJECTED) return StepResult.BLOCKED
        }
        return StepResult.DONE
    }

    /** Read one key now (a screen being opened); false if it could not be read. */
    suspend fun refresh(key: String): Boolean {
        val token = tokens.get(TokenKind.ADMIN) ?: return false
        return fetch(token, key) == Fetch.OK
    }

    private enum class Fetch { OK, FAILED, TOKEN_REJECTED }

    private suspend fun fetch(token: String, key: String): Fetch =
        when (val r = api.adminGet(token, CacheKeys.path(key))) {
            is ApiResult.Ok -> {
                cache.put(CacheEntity(key, r.value, clock.nowMs()))
                Fetch.OK
            }
            is ApiResult.HttpError -> when {
                r.code == 401 -> {
                    settings.setAdminTokenStatus(TokenStatus.REJECTED)
                    Fetch.TOKEN_REJECTED
                }
                key == CacheKeys.FARM && r.code == 404 -> {
                    cache.put(CacheEntity(key, CacheKeys.NO_FARM, clock.nowMs()))
                    Fetch.OK
                }
                // the plan or section is gone from the server: drop the stale copy
                r.code == 404 && key != CacheKeys.FARM -> {
                    cache.delete(key)
                    Fetch.FAILED
                }
                else -> Fetch.FAILED
            }
            is ApiResult.NetworkError -> Fetch.FAILED
        }

    private suspend fun activePlanIds(): List<String> {
        val text = cache.get(CacheKeys.PLANS)?.json ?: return emptyList()
        return runCatching {
            json.parseToJsonElement(text).jsonObject["plans"]!!.jsonArray
                .map { it.jsonObject }
                .filter { !it["archived"]!!.jsonPrimitive.boolean }
                .map { it["id"]!!.jsonPrimitive.content }
        }.getOrDefault(emptyList())
    }

    companion object {
        val MIN_INTERVAL_MS = TimeUnit.MINUTES.toMillis(10)
    }
}
