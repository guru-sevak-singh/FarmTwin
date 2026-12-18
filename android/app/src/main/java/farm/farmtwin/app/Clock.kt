package farm.farmtwin.app

/** Wall-clock time, replaceable in tests. Never used for a point's recorded_at (design D2). */
fun interface Clock {
    fun nowMs(): Long

    companion object {
        val SYSTEM = Clock { System.currentTimeMillis() }
    }
}
