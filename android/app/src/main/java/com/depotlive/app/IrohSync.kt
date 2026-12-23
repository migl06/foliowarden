package com.depotlive.app

import android.content.Context
import computer.iroh.Endpoint
import computer.iroh.EndpointAddr
import computer.iroh.EndpointId
import computer.iroh.EndpointOptions
import computer.iroh.IrohAndroid
import computer.iroh.SecretKey
import computer.iroh.presetN0
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import java.io.File

/**
 * One request/response with the paired PC over iroh: end-to-end encrypted, the PC is addressed by its public key.
 * Counterpart: backend/device_sync.py.
 */
object IrohSync {
    private val ALPN = "depotlive/sync/1".toByteArray()
    private const val MAX_REPLY = 64 shl 20
    private var contextInstalled = false

    /** iroh reads the phone's DNS settings through the app context; once per process. */
    @Synchronized
    private fun install(context: Context) {
        if (contextInstalled) return
        IrohAndroid.installAndroidContext(context.applicationContext)
        contextInstalled = true
    }

    /** This phone's identity, which the PC remembers. Kept out of Android backups on purpose. */
    private fun secretKey(context: Context): ByteArray {
        val file = File(context.noBackupFilesDir, "iroh.key")
        if (file.length() == 32L) return file.readBytes()
        val key = SecretKey.generate().toBytes()
        file.writeBytes(key)
        return key
    }

    @JvmStatic
    fun exchange(context: Context, id: String, relay: String, addrs: List<String>, request: String): String = runBlocking {
        install(context)
        // the PC may wait for the user to confirm a new pairing
        withTimeout(120_000) {
            val endpoint = Endpoint.bind(EndpointOptions(preset = presetN0(), secretKey = secretKey(context)))
            try {
                val address = EndpointAddr(EndpointId.fromString(id), relay.ifEmpty { null }, addrs)
                val connection = withTimeout(20_000) { endpoint.connect(address, ALPN) }
                val stream = connection.openBi()
                stream.send().writeAll(request.toByteArray())
                stream.send().finish()
                val reply = stream.recv().readToEnd(MAX_REPLY.toUInt())
                connection.close(0, "done".toByteArray())
                String(reply)
            } finally {
                endpoint.shutdown()
            }
        }
    }
}
