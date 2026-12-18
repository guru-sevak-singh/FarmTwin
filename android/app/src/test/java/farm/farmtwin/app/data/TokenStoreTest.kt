package farm.farmtwin.app.data

import android.content.pm.ApplicationInfo
import farm.farmtwin.app.TestEnv
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** Spec phone-setup: tokens stored encrypted, never shown, never backed up. */
@RunWith(RobolectricTestRunner::class)
class TokenStoreTest {
    private val env = TestEnv()
    private val device = "ftd_Abc123SecretDeviceToken_wXyZ"
    private val admin = "fta_AdminSecretValue_9876"

    @After
    fun tearDown() = env.close()

    @Test
    fun onlyCiphertextIsStored() = runBlocking<Unit> {
        env.tokens.save(TokenKind.DEVICE, device)
        env.tokens.save(TokenKind.ADMIN, admin)
        val bytes = env.tokenFile.readBytes()
        val text = String(bytes, Charsets.ISO_8859_1)
        assertTrue(bytes.isNotEmpty())
        for (secret in listOf(device, admin, "Abc123Secret", "SecretValue", "wXyZ")) {
            assertFalse("plaintext '$secret' found in the token file", text.contains(secret))
        }
        assertEquals(device, env.tokens.get(TokenKind.DEVICE))
        assertEquals(admin, env.tokens.get(TokenKind.ADMIN))
    }

    @Test
    fun tokensAreShownMaskedToTheLast4Characters() = runBlocking<Unit> {
        assertNull(env.tokens.masked(TokenKind.DEVICE).first())
        env.tokens.save(TokenKind.DEVICE, "  $device \n") // pasted with spaces
        assertEquals("••••••••wXyZ", env.tokens.masked(TokenKind.DEVICE).first())
        assertEquals(device, env.tokens.get(TokenKind.DEVICE))
    }

    @Test
    fun clearRemovesTheToken() = runBlocking<Unit> {
        env.tokens.save(TokenKind.ADMIN, admin)
        env.tokens.clear(TokenKind.ADMIN)
        assertNull(env.tokens.get(TokenKind.ADMIN))
    }

    @Test
    fun backupsAreOff() {
        val info = TestEnv.context().applicationInfo
        assertEquals(0, info.flags and ApplicationInfo.FLAG_ALLOW_BACKUP)
    }
}
