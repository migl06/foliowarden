package io.github.migl06.foliowarden;

import java.io.File;
import java.util.function.Supplier;

/** This phone's iroh key, which the PC remembers, encrypted with the data key. Kept out of Android backups on purpose. */
final class PhoneIdentity {
    private PhoneIdentity() {}

    private static final String PURPOSE = "iroh.key";
    private static final int PLAIN = 32;      // how earlier versions stored it

    /** An unencrypted key is encrypted here. One that does not open is an error, never a reason for a new one: the PC would not know it. */
    static synchronized byte[] load(File file, byte[] dataKey, Supplier<byte[]> fresh) throws Exception {
        byte[] stored = file.exists() ? DataKey.read(file) : new byte[0];
        if (SealedBox.is(stored)) return SealedBox.open(dataKey, PURPOSE, stored);
        byte[] key = stored.length == PLAIN ? stored : fresh.get();
        byte[] sealed = SealedBox.seal(dataKey, PURPOSE, key);
        if (!java.util.Arrays.equals(key, SealedBox.open(dataKey, PURPOSE, sealed))) throw new java.io.IOException("iroh.key");
        DataKey.replace(file, sealed);
        return key;
    }

    /** After a reset of the data key: an encrypted one can no longer be opened. */
    static synchronized void forget(File file) throws java.io.IOException {
        if (file.exists() && SealedBox.is(DataKey.read(file)) && !file.delete()) throw new java.io.IOException("iroh.key");
    }
}
