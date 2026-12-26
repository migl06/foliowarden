package io.github.migl06.foliowarden;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import org.junit.Before;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;

import java.io.File;
import java.security.UnrecoverableKeyException;

import javax.crypto.AEADBadTagException;

/** The key handling with a stand-in for the Android Keystore, which does not exist in these tests. */
public class DataKeyTest {
    private static final class FakeStore implements DataKey.Wrapper {
        byte[] own;
        int failures;
        int asked;
        private void answer() { asked++; if (failures > 0) { failures--; throw new IllegalStateException("busy"); } }
        @Override public byte[] wrap(byte[] key) throws Exception {
            answer();
            if (own == null) { own = new byte[32]; new java.security.SecureRandom().nextBytes(own); }
            return SealedBox.seal(own, "store", key);
        }
        @Override public byte[] unwrap(byte[] wrapped) throws Exception {
            answer();
            if (own == null) throw new UnrecoverableKeyException();
            if (!SealedBox.is(wrapped)) throw new AEADBadTagException();
            return SealedBox.open(own, "store", wrapped);
        }
        @Override public void delete() { own = null; }
    }

    @Rule public TemporaryFolder folder = new TemporaryFolder();
    private final FakeStore store = new FakeStore();
    private File file;

    @Before public void setUp() { file = new File(folder.getRoot(), "data.key"); }

    private DataKey started() { return new DataKey(file, store, 0); }      // the app after a new start

    private DataKey.Problem problem() { return assertThrows(DataKey.Problem.class, () -> started().getNow()); }

    @Test public void theSameKeyAfterEveryStartAndNeverInTheOpen() throws Exception {
        byte[] key = started().get();
        assertEquals(32, key.length);
        assertArrayEquals(key, started().get());
        assertEquals(DataKey.id(key), DataKey.id(started().get()));
        String raw = new String(DataKey.read(file), "ISO-8859-1");
        assertFalse(raw.contains(new String(key, "ISO-8859-1")));
    }

    @Test public void aLostKeyIsReportedAndNothingIsReplaced() throws Exception {
        started().get();
        byte[] before = DataKey.read(file);
        store.own = null;
        assertTrue(problem().lost);
        assertArrayEquals(before, DataKey.read(file));
        store.own = new byte[32];      // another key under the same name
        assertTrue(problem().lost);
        assertArrayEquals(before, DataKey.read(file));
    }

    @Test public void aStoreThatDoesNotAnswerIsNotALostKey() throws Exception {
        byte[] key = started().get();
        store.failures = 2;
        assertArrayEquals(key, started().get());      // a short failure passes
        store.failures = 3;
        assertFalse(problem().lost);
        assertArrayEquals(key, started().get());
    }

    @Test public void afterAFailureTheStoreIsLeftAloneForAWhile() throws Exception {
        started().get();
        DataKey k = started();
        store.failures = 3;
        assertThrows(DataKey.Problem.class, k::get);
        int asked = store.asked;
        assertThrows(DataKey.Problem.class, k::get);
        assertEquals(asked, store.asked);
        k.getNow();
        k.get();
    }

    @Test public void withoutAStoreThereIsNoKeyAndNoFile() {
        store.failures = 99;
        assertFalse(problem().lost);
        assertFalse(file.exists());
    }

    @Test public void onlyAResetMakesANewKey() throws Exception {
        String old = DataKey.id(started().get());
        store.own = null;
        started().reset();
        assertNotEquals(old, DataKey.id(started().get()));
    }

    @Test public void aBoxOpensOnlyUnchangedAndForItsPurpose() throws Exception {
        byte[] key = new byte[32], box = SealedBox.seal(key, "a", "Muster".getBytes());
        assertEquals("Muster", new String(SealedBox.open(key, "a", box)));
        assertThrows(java.security.GeneralSecurityException.class, () -> SealedBox.open(key, "b", box));
        for (int i = 0; i < box.length; i++) {
            byte[] bad = box.clone();
            bad[i] ^= 1;
            assertThrows(java.security.GeneralSecurityException.class, () -> SealedBox.open(key, "a", bad));
        }
    }

    @Test public void theIdentityOfThePhoneSurvivesTheEncryption() throws Exception {
        File iroh = new File(folder.getRoot(), "iroh.key");
        byte[] mine = new byte[32], key = started().get();
        java.util.Arrays.fill(mine, (byte) 7);
        DataKey.replace(iroh, mine);
        java.util.function.Supplier<byte[]> none = () -> { throw new AssertionError("a new identity"); };
        assertArrayEquals(mine, PhoneIdentity.load(iroh, key, none));
        assertTrue(SealedBox.is(DataKey.read(iroh)));
        assertArrayEquals(mine, PhoneIdentity.load(iroh, key, none));
        assertThrows(Exception.class, () -> PhoneIdentity.load(iroh, new byte[32], none));      // wrong key: an error, the file stays
        assertArrayEquals(mine, PhoneIdentity.load(iroh, key, none));
        PhoneIdentity.forget(iroh);
        assertFalse(iroh.exists());
        byte[] fresh = PhoneIdentity.load(iroh, key, () -> new byte[]{1, 2, 3});
        assertArrayEquals(fresh, PhoneIdentity.load(iroh, key, none));
    }
}
