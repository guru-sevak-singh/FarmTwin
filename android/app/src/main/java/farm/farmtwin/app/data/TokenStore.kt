package farm.farmtwin.app.data

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import java.security.KeyStore
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Encrypts and decrypts token bytes. The output holds the IV followed by the ciphertext. */
interface TokenCipher {
    fun encrypt(plain: ByteArray): ByteArray
    fun decrypt(blob: ByteArray): ByteArray
}

/** AES-GCM with a given key; the Keystore and the tests both use it. */
open class AesGcmCipher(private val key: () -> SecretKey) : TokenCipher {
    override fun encrypt(plain: ByteArray): ByteArray {
        val c = Cipher.getInstance(TRANSFORMATION)
        c.init(Cipher.ENCRYPT_MODE, key())
        return c.iv + c.doFinal(plain)
    }

    override fun decrypt(blob: ByteArray): ByteArray {
        val c = Cipher.getInstance(TRANSFORMATION)
        c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(TAG_BITS, blob, 0, IV_BYTES))
        return c.doFinal(blob, IV_BYTES, blob.size - IV_BYTES)
    }

    companion object {
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val IV_BYTES = 12
        const val TAG_BITS = 128
    }
}

/**
 * AES-256-GCM key made in the Android Keystore (design D7): hardware-backed on the Moto G45
 * and never exportable, so the stored ciphertext is useless off this phone.
 */
class KeystoreTokenCipher : AesGcmCipher(::keystoreKey) {
    companion object {
        private const val ALIAS = "farmtwin_tokens"

        private fun keystoreKey(): SecretKey {
            val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            (ks.getKey(ALIAS, null) as? SecretKey)?.let { return it }
            val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
            gen.init(
                KeyGenParameterSpec.Builder(
                    ALIAS,
                    KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
                )
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256)
                    .build(),
            )
            return gen.generateKey()
        }
    }
}

enum class TokenKind { DEVICE, ADMIN }

/**
 * Tokens are kept only as ciphertext in their own DataStore file (spec phone-setup), which
 * is excluded from backups. A full token is never shown: see [mask].
 */
class TokenStore(private val store: DataStore<Preferences>, private val cipher: TokenCipher) {
    private fun key(kind: TokenKind) = stringPreferencesKey("${kind.name.lowercase()}_token_enc")

    suspend fun save(kind: TokenKind, token: String) {
        val clean = token.trim()
        require(clean.isNotEmpty()) { "empty token" }
        val blob = cipher.encrypt(clean.toByteArray(Charsets.UTF_8))
        store.edit { it[key(kind)] = Base64.getEncoder().encodeToString(blob) }
    }

    suspend fun get(kind: TokenKind): String? {
        val enc = store.data.first()[key(kind)] ?: return null
        return String(cipher.decrypt(Base64.getDecoder().decode(enc)), Charsets.UTF_8)
    }

    suspend fun clear(kind: TokenKind) {
        store.edit { it.remove(key(kind)) }
    }

    /** The saved token as dots and its last 4 characters, or null if none is saved. */
    fun masked(kind: TokenKind): Flow<String?> = store.data.map { p ->
        p[key(kind)]?.let { enc ->
            runCatching { mask(String(cipher.decrypt(Base64.getDecoder().decode(enc)), Charsets.UTF_8)) }
                .getOrNull()
        }
    }

    companion object {
        fun mask(token: String): String = "••••••••" + token.takeLast(4)
    }
}
