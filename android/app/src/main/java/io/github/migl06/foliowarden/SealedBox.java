package io.github.migl06.foliowarden;

import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;

import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/** AES-256-GCM: "FWD1", nonce, ciphertext with tag. The purpose is bound to it: a box for one purpose does not open as another. */
final class SealedBox {
    private SealedBox() {}

    private static final byte[] MAGIC = {'F', 'W', 'D', '1'};
    private static final int NONCE = 12, TAG = 16;

    static boolean is(byte[] data) {
        return data.length >= MAGIC.length + NONCE + TAG && Arrays.equals(Arrays.copyOf(data, MAGIC.length), MAGIC);
    }

    static byte[] seal(byte[] key, String purpose, byte[] plain) throws GeneralSecurityException {
        byte[] nonce = new byte[NONCE];
        new SecureRandom().nextBytes(nonce);
        byte[] sealed = cipher(Cipher.ENCRYPT_MODE, key, purpose, nonce, 0).doFinal(plain);
        byte[] out = Arrays.copyOf(MAGIC, MAGIC.length + NONCE + sealed.length);
        System.arraycopy(nonce, 0, out, MAGIC.length, NONCE);
        System.arraycopy(sealed, 0, out, MAGIC.length + NONCE, sealed.length);
        return out;
    }

    static byte[] open(byte[] key, String purpose, byte[] box) throws GeneralSecurityException {
        if (!is(box)) throw new GeneralSecurityException("not a sealed value");
        int start = MAGIC.length + NONCE;
        return cipher(Cipher.DECRYPT_MODE, key, purpose, box, MAGIC.length).doFinal(box, start, box.length - start);
    }

    private static Cipher cipher(int mode, byte[] key, String purpose, byte[] nonce, int at) throws GeneralSecurityException {
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
        c.init(mode, new SecretKeySpec(key, "AES"), new GCMParameterSpec(TAG * 8, nonce, at, NONCE));
        c.updateAAD(purpose.getBytes(java.nio.charset.StandardCharsets.UTF_8));
        return c;
    }
}
