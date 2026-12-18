package farm.farmtwin.app.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class WarningTextTest {
    @Test
    fun serverMessageGetsAFullStopOnlyWhenMissing() {
        assertEquals("Batch refused.", asSentence("Batch refused"))
        assertEquals("Batch refused.", asSentence("Batch refused."))
        assertEquals("Too big!", asSentence(" Too big! "))
        assertEquals("", asSentence(null))
    }
}
