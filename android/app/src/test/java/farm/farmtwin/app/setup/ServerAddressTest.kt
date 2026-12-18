package farm.farmtwin.app.setup

import farm.farmtwin.app.setup.ServerAddress.Reason
import farm.farmtwin.app.setup.ServerAddress.Result
import org.junit.Assert.assertEquals
import org.junit.Test

class ServerAddressTest {
    private fun ok(input: String) = (ServerAddress.validate(input) as Result.Ok).url
    private fun invalid(input: String) = (ServerAddress.validate(input) as Result.Invalid).reason

    @Test
    fun defaultIsTheProductionServer() {
        assertEquals("https://farmtwin.onrender.com", ServerAddress.DEFAULT)
        assertEquals(ServerAddress.DEFAULT, ok(ServerAddress.DEFAULT))
    }

    @Test
    fun httpsIsAccepted() {
        assertEquals("https://farmtwin.onrender.com", ok(" https://farmtwin.onrender.com/ "))
        assertEquals("https://example.com:8443", ok("https://example.com:8443"))
    }

    @Test
    fun insecurePublicAddressIsRefused() {
        assertEquals(Reason.HTTP_NOT_ALLOWED, invalid("http://example.com"))
        assertEquals(Reason.HTTP_NOT_ALLOWED, invalid("http://8.8.8.8:8000"))
        assertEquals(Reason.HTTP_NOT_ALLOWED, invalid("http://172.32.0.1"))
    }

    @Test
    fun httpToPrivateOrEmulatorAddressIsAllowed() {
        assertEquals("http://192.168.1.20:8000", ok("http://192.168.1.20:8000"))
        assertEquals("http://10.0.2.2:8000", ok("http://10.0.2.2:8000"))
        assertEquals("http://172.20.1.5:8000", ok("http://172.20.1.5:8000"))
        assertEquals("http://localhost:8000", ok("http://localhost:8000"))
    }

    @Test
    fun notAUrl() {
        assertEquals(Reason.NOT_A_URL, invalid("farmtwin.onrender.com"))
        assertEquals(Reason.NOT_A_URL, invalid(""))
        assertEquals(Reason.NOT_A_URL, invalid("ftp://example.com"))
        assertEquals(Reason.NOT_A_URL, invalid("https://example.com/?x=1"))
    }
}
