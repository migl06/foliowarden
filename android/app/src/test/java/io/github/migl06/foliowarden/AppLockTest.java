package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/** The password of the app, with a made-up clock and key. */
public class AppLockTest {
    private static final String PASSWORD = "Grüner Tee 7", OTHER = "Kalter Kaffee";
    private static final long MINUTE = 60_000;

    @Rule public TemporaryFolder folder = new TemporaryFolder();
    private long now = 1_000_000;
    private DataKey.Problem noKey;

    private AppLock started() {
        byte[] key = new byte[32];
        Arrays.fill(key, (byte) 7);
        return new AppLock(folder.getRoot(), () -> now, () -> { if (noKey != null) throw noKey; return key; });
    }

    private AppLock on() throws Exception { AppLock l = started(); l.turnOn(PASSWORD); return l; }

    private interface Try { void run() throws AppLock.Refused; }
    private static AppLock.Refused refused(String code, Try t) {
        AppLock.Refused r = assertThrows(AppLock.Refused.class, t::run);
        assertEquals(code, r.code);
        return r;
    }

    @Test public void offUntilSwitchedOn() {
        AppLock l = started();
        l.lock();
        now += 1000 * MINUTE;
        assertFalse(l.on());
        assertFalse(l.locked());
        assertFalse(l.mustCover());
        assertEquals(-1, l.remaining());
        assertEquals(0, folder.getRoot().list().length);
        refused("is_off", () -> l.login(PASSWORD));
        refused("is_off", () -> l.setBiometric(true));
    }

    @Test public void asksAfterEveryStart() throws Exception {
        assertFalse(on().locked());
        AppLock l = started();
        assertTrue(l.on());
        assertTrue(l.locked());
        refused("wrong", () -> l.login(OTHER));
        assertTrue(l.locked());
        l.login("Gru\u0308ner Tee 7");      // the same letters, typed another way
        assertFalse(l.locked());
    }

    @Test public void passwordIsNotInTheFile() throws Exception {
        on();
        String text = new String(DataKey.read(new File(folder.getRoot(), "app.lock")), StandardCharsets.ISO_8859_1);
        assertFalse(text.contains("Tee"));
    }

    @Test public void locksAfterTheTimeWithoutUse() throws Exception {
        AppLock l = on();
        now += 4 * MINUTE;
        l.used();
        now += 5 * MINUTE - 1;
        assertFalse(l.locked());
        now += 1;
        l.used();      // too late: a touch opens nothing
        assertTrue(l.locked());
        l.login(PASSWORD);
        l.setMinutes(0);
        now += 10_000 * MINUTE;
        assertFalse(l.locked());
        assertEquals(-1, l.remaining());
        refused("failed", () -> l.setMinutes(7));
        assertEquals(0, started().minutes());
    }

    @Test public void aFetchHoldsItOpenForAWhile() throws Exception {
        AppLock l = on();
        l.setMinutes(1);
        l.fetching(true);
        now += 9 * MINUTE;
        assertFalse(l.locked());
        l.fetching(false);
        now += MINUTE - 1;
        assertFalse(l.locked());
        l.fetching(true);
        now += 10 * MINUTE;
        assertTrue(l.locked());
        l.fetching(true);      // a page that is still busy does not open it again
        assertTrue(l.locked());
    }

    @Test public void coversOnlyAPageWithData() throws Exception {
        AppLock l = on();
        l.pageShows(true);
        assertFalse(l.mustCover());
        now += 5 * MINUTE;
        assertTrue(l.mustCover());
        l.pageShows(false);
        assertFalse(l.mustCover());
    }

    @Test public void changeAndOffAskForThePassword() throws Exception {
        AppLock l = on();
        l.setMinutes(15);
        refused("length", () -> l.change(PASSWORD, "kurz"));
        refused("wrong", () -> l.change(OTHER, OTHER));
        l.change(PASSWORD, OTHER);
        assertEquals(15, l.minutes());
        refused("wrong", () -> l.turnOff(PASSWORD));
        l.turnOff(OTHER);
        assertFalse(l.on());
        assertFalse(started().on());
        refused("length", () -> l.turnOn("kurz"));
        assertFalse(l.on());
    }

    @Test public void waitsAfterWrongTriesAlsoAfterANewStart() throws Exception {
        on();
        for (int i = 0; i < 3; i++) refused("wrong", () -> started().login(OTHER));
        assertEquals(5, refused("wait", () -> started().login(PASSWORD)).seconds);
        now += 5_000;
        refused("wrong", () -> started().login(OTHER));
        now += 9_999;
        assertEquals(1, refused("wait", () -> started().login(PASSWORD)).seconds);
        now = 10;      // the phone was started again: its clock begins at zero
        assertEquals(10, refused("wait", () -> started().login(PASSWORD)).seconds);
        now += 10_000;
        started().login(PASSWORD);
        refused("wrong", () -> started().login(OTHER));      // counts from the start
        started().login(PASSWORD);
    }

    @Test public void theWaitEndsAtFiveMinutes() throws Exception {
        on();
        AppLock l = started();
        for (int i = 0; i < 12; i++) { now += AppLock.MAX_WAIT_MS; refused("wrong", () -> l.login(OTHER)); }
        assertEquals(300, refused("wait", () -> l.login(PASSWORD)).seconds);
    }

    @Test public void biometricOnlyIfChosenAndOnlyWhileOpen() throws Exception {
        AppLock l = on();
        refused("failed", l::recognised);
        l.setBiometric(true);
        l.lock();
        refused("locked", () -> l.setBiometric(false));
        refused("locked", () -> l.setMinutes(60));
        l.recognised();
        assertFalse(l.locked());
        assertTrue(started().biometric());
        l.change(PASSWORD, OTHER);
        assertTrue(l.biometric());
    }

    @Test public void aBrokenSettingOpensNothing() throws Exception {
        on();
        DataKey.replace(new File(folder.getRoot(), "app.lock"), new byte[]{1, 2, 3});
        AppLock l = started();
        assertTrue(l.locked());
        refused("wrong", () -> l.login(PASSWORD));
        refused("wrong", () -> l.login(""));
    }

    @Test public void withoutTheKeyItSaysSoAndCountsNoTry() throws Exception {
        on();
        noKey = new DataKey.Problem(true, null);
        for (int i = 0; i < 5; i++) refused("key_lost", () -> started().login(PASSWORD));
        noKey = new DataKey.Problem(false, null);
        refused("key_unavailable", () -> started().login(PASSWORD));
        noKey = null;
        started().login(PASSWORD);
    }
}
