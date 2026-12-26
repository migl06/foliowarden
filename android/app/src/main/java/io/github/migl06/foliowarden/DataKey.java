package io.github.migl06.foliowarden;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyPermanentlyInvalidatedException;
import android.security.keystore.KeyProperties;
import android.util.Log;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.security.Key;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.UnrecoverableKeyException;
import java.util.Arrays;

import javax.crypto.AEADBadTagException;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * The key for the data on this phone: random, stored only wrapped by a key that never leaves the Android Keystore. The app's
 * JavaScript (frontend/src/local/vault.js) gets it once per start, so that not every read crosses the bridge.
 * The Keystore key asks for no fingerprint and no unlocked screen: widget, background sync and alarms run on a locked phone.
 * A key that cannot be opened is never replaced on its own, only by reset().
 */
final class DataKey {
    /** lost: it will not come back. Otherwise the Keystore did not answer, which may pass. */
    static final class Problem extends Exception {
        final boolean lost;
        Problem(boolean lost, Throwable cause) { super(lost ? "data key lost" : "key store not available", cause); this.lost = lost; }
        String code() { return lost ? "lost" : "unavailable"; }
    }

    interface Wrapper {
        byte[] wrap(byte[] key) throws Exception;
        byte[] unwrap(byte[] wrapped) throws Exception;
        void delete() throws Exception;
    }

    private static final int SIZE = 32, TRIES = 3;
    private static final long QUIET_NS = 10_000_000_000L;
    private static DataKey instance;

    private final File file;
    private final Wrapper wrapper;
    private final long pauseMs;
    private byte[] key;
    private Problem last;
    private long lastAt;

    DataKey(File file, Wrapper wrapper, long pauseMs) { this.file = file; this.wrapper = wrapper; this.pauseMs = pauseMs; }

    static synchronized DataKey of(Context ctx) {
        if (instance == null) instance = new DataKey(new File(ctx.getNoBackupFilesDir(), "data.key"), new Keystore(), 100);
        return instance;
    }

    /** The key, made on first use. A failure is repeated for some seconds without asking the Keystore again (drawing the widget asks often). */
    synchronized byte[] get() throws Problem {
        if (last != null && System.nanoTime() - lastAt < QUIET_NS) throw last;
        return getNow();
    }

    synchronized byte[] getNow() throws Problem {
        if (key != null) return key.clone();
        for (int i = 1; ; i++) {
            try {
                key = file.exists() ? load() : create();
                last = null;
                return key.clone();
            } catch (Problem e) {
                if (i < TRIES) {
                    try { Thread.sleep(pauseMs); continue; } catch (InterruptedException x) { Thread.currentThread().interrupt(); }
                }
                last = e;
                lastAt = System.nanoTime();
                throw e;
            }
        }
    }

    /** Only when the user asked for it: what the old key protected stays unreadable for good. */
    synchronized void reset() throws Problem {
        key = null;
        last = null;
        if (file.exists() && !file.delete()) throw new Problem(false, new IOException("data.key not deleted"));
        try { wrapper.delete(); } catch (Exception e) { throw new Problem(false, e); }
        getNow();
    }

    /** Tells two keys apart without giving away anything about them. */
    static String id(byte[] key) {
        try {
            MessageDigest d = MessageDigest.getInstance("SHA-256");
            d.update("foliowarden key id".getBytes(java.nio.charset.StandardCharsets.UTF_8));
            StringBuilder s = new StringBuilder();
            for (byte b : Arrays.copyOf(d.digest(key), 8)) s.append(Character.forDigit((b >> 4) & 15, 16)).append(Character.forDigit(b & 15, 16));
            return s.toString();
        } catch (java.security.NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private byte[] load() throws Problem {
        byte[] wrapped;
        try { wrapped = read(file); } catch (IOException e) { throw new Problem(false, e); }
        byte[] k = unwrap(wrapped);
        if (k.length != SIZE) throw new Problem(true, null);
        return k;
    }

    private byte[] create() throws Problem {
        byte[] fresh = new byte[SIZE];
        new SecureRandom().nextBytes(fresh);
        try {
            byte[] wrapped = wrapper.wrap(fresh);
            if (!Arrays.equals(fresh, wrapper.unwrap(wrapped))) throw new IOException("the key store returned another key");
            replace(file, wrapped);
            return fresh;
        } catch (Exception e) {
            throw new Problem(false, e);      // nothing depends on this key yet
        }
    }

    private byte[] unwrap(byte[] wrapped) throws Problem {
        try {
            return wrapper.unwrap(wrapped);
        } catch (AEADBadTagException | KeyPermanentlyInvalidatedException | UnrecoverableKeyException e) {
            throw new Problem(true, e);
        } catch (Exception e) {
            throw new Problem(false, e);
        }
    }

    /* ---------------------------------------------------------------- files */

    static byte[] read(File file) throws IOException {
        byte[] out = new byte[(int) file.length()];
        try (java.io.DataInputStream in = new java.io.DataInputStream(new FileInputStream(file))) { in.readFully(out); }
        return out;
    }

    /** The old content or the new one, never half of it: also after a crash. */
    static void replace(File file, byte[] content) throws IOException {
        File tmp = new File(file.getPath() + ".new");
        try (FileOutputStream out = new FileOutputStream(tmp)) {
            out.write(content);
            out.getFD().sync();
        }
        if (!Arrays.equals(content, read(tmp)) || !tmp.renameTo(file)) throw new IOException(file.getName() + " not written");
    }

    /* ---------------------------------------------------------------- Android Keystore */

    private static final class Keystore implements Wrapper {
        private static final String STORE = "AndroidKeyStore", ALIAS = "foliowarden-data", CIPHER = "AES/GCM/NoPadding";
        private static final int NONCE = 12;

        private static KeyStore store() throws Exception {
            KeyStore ks = KeyStore.getInstance(STORE);
            ks.load(null);
            return ks;
        }

        @Override public byte[] wrap(byte[] key) throws Exception {
            Key own = store().getKey(ALIAS, null);
            Cipher c = Cipher.getInstance(CIPHER);
            c.init(Cipher.ENCRYPT_MODE, own != null ? own : generate());
            byte[] nonce = c.getIV(), sealed = c.doFinal(key);      // the Keystore insists on choosing the nonce
            if (nonce.length != NONCE) throw new IllegalStateException("nonce");
            byte[] out = Arrays.copyOf(nonce, NONCE + sealed.length);
            System.arraycopy(sealed, 0, out, NONCE, sealed.length);
            return out;
        }

        @Override public byte[] unwrap(byte[] wrapped) throws Exception {
            if (wrapped.length <= NONCE) throw new AEADBadTagException("too short");
            Key own = store().getKey(ALIAS, null);
            if (own == null) throw new UnrecoverableKeyException("no key in the key store");
            Cipher c = Cipher.getInstance(CIPHER);
            c.init(Cipher.DECRYPT_MODE, own, new GCMParameterSpec(128, wrapped, 0, NONCE));
            return c.doFinal(wrapped, NONCE, wrapped.length - NONCE);
        }

        @Override public void delete() throws Exception { store().deleteEntry(ALIAS); }

        private static SecretKey generate() throws Exception {
            KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE);
            g.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256).build());
            Log.i("DataKey", "new key in the key store");
            return g.generateKey();
        }
    }
}
