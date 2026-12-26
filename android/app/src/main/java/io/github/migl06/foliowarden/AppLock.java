package io.github.migl06.foliowarden;

import android.content.Context;
import android.os.SystemClock;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.text.Normalizer;
import java.util.Arrays;
import java.util.Properties;

import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;

/**
 * The optional password of the app on this phone (on the PC: backend/applock.py, same choices and waiting times). Off until the
 * user switches it on. The setting is a file of this phone alone: neither the sync nor a backup contains it.
 * It keeps people at the unlocked phone out of the app. Background sync, alarms and widget go on; they only ask on(), to name no amounts.
 */
final class AppLock {
    static final int[] MINUTES = {1, 5, 15, 30, 60, 0};      // 0: only at the start
    static final int DEFAULT_MINUTES = 5, MIN_LENGTH = 6, MAX_LENGTH = 1024;
    static final int FREE_TRIES = 3;
    static final long FIRST_WAIT_MS = 5_000, MAX_WAIT_MS = 300_000;
    static final long FETCH_MS = 600_000;      // so long a fetch from a broker keeps the app open: the user is in the broker's window or with a TAN
    private static final int ROUNDS = 200_000;
    private static final String PURPOSE = "app lock";

    /** Goes on while the phone sleeps, and nobody can set it. Starts again with the phone. */
    interface Clock { long now(); }
    interface Keys { byte[] get() throws DataKey.Problem; }

    /** code: a text lock.* of the app, or key_lost / key_unavailable. */
    static final class Refused extends Exception {
        final String code;
        final long seconds;
        Refused(String code, long seconds) { super(code); this.code = code; this.seconds = seconds; }
        Refused(String code) { this(code, 0); }
    }

    private static AppLock instance;

    static synchronized AppLock of(Context ctx) {
        if (instance == null) {
            Context app = ctx.getApplicationContext();
            instance = new AppLock(app.getNoBackupFilesDir(), SystemClock::elapsedRealtime, () -> DataKey.of(app).getNow());
        }
        return instance;
    }

    private final File file, tries;
    private final Clock clock;
    private final Keys keys;
    private final Object guess = new Object();      // one try at a time; never held while the screen asks

    private Properties cfg;      // null: no password
    private boolean open;
    private long last, hold;
    private boolean shown;       // the page may show data

    AppLock(File folder, Clock clock, Keys keys) {
        file = new File(folder, "app.lock");
        tries = new File(folder, "app.lock.tries");
        this.clock = clock;
        this.keys = keys;
        if (file.exists()) {      // an unreadable one counts as a password nobody knows
            try { cfg = read(file); } catch (IOException | IllegalArgumentException e) { cfg = new Properties(); }
        }
    }

    /* ---------------------------------------------------------------- state */

    synchronized boolean on() { return cfg != null; }

    synchronized int minutes() {
        int n = cfg == null ? DEFAULT_MINUTES : number(cfg, "minutes", DEFAULT_MINUTES);
        return known(n) ? n : DEFAULT_MINUTES;
    }

    synchronized boolean biometric() { return cfg != null && "true".equals(cfg.getProperty("biometric")); }

    synchronized boolean locked() {
        if (cfg == null) return false;
        if (open && minutes() > 0 && remaining() <= 0) lock();
        return !open;
    }

    /** Milliseconds until it locks by itself, -1: never. */
    synchronized long remaining() {
        if (cfg == null || minutes() == 0) return -1;
        return Math.max(0, Math.max(last + minutes() * 60_000L, hold) - clock.now());
    }

    synchronized void lock() { open = false; hold = 0; }

    /** A touch, a key or scrolling. Too late, it opens nothing. */
    synchronized void used() { if (cfg != null && !locked()) last = clock.now(); }

    /** A fetch from a broker begins (or stores its result now), or ends. */
    synchronized void fetching(boolean busy) {
        if (cfg == null || locked()) return;
        if (busy) hold = clock.now() + FETCH_MS;
        else if (hold != 0) { last = clock.now(); hold = 0; }
    }

    private void begin() { open = true; last = clock.now(); hold = 0; }

    /** Whether a page that may show data is on the screen: true once the page was told that the app is open, false when a new one loads. */
    synchronized void pageShows(boolean data) { shown = data; }
    synchronized boolean mustCover() { return locked() && shown; }

    /* ---------------------------------------------------------------- the setting */

    void turnOn(String password) throws Refused {
        if (on()) throw new Refused("is_on");
        set(password, DEFAULT_MINUTES, false);
    }

    void login(String password) throws Refused {
        check(password);
        synchronized (this) { begin(); }
    }

    void change(String old, String password) throws Refused {
        length(password);      // first: a new password that is too short must not cost a try
        check(old);
        set(password, minutes(), biometric());
    }

    void turnOff(String password) throws Refused {
        check(password);
        synchronized (this) {
            if (file.exists() && !file.delete()) throw new Refused("failed");
            cfg = null;
            lock();
        }
    }

    synchronized void setMinutes(int n) throws Refused {
        if (!known(n)) throw new Refused("failed");
        keep("minutes", String.valueOf(n));
    }

    synchronized void setBiometric(boolean use) throws Refused { keep("biometric", String.valueOf(use)); }

    /** Android has recognised the user. */
    synchronized void recognised() throws Refused {
        if (!biometric()) throw new Refused("failed");
        begin();
    }

    private void keep(String name, String value) throws Refused {
        if (cfg == null) throw new Refused("is_off");
        if (locked()) throw new Refused("locked");
        Properties next = new Properties();
        next.putAll(cfg);
        next.setProperty(name, value);
        store(file, next);
        cfg = next;
    }

    private void set(String password, int minutes, boolean biometric) throws Refused {
        length(password);
        byte[] salt = new byte[16];
        new SecureRandom().nextBytes(salt);
        String kind = kind();
        Properties next = new Properties();
        try {
            next.setProperty("hash", hex(SealedBox.seal(key(), PURPOSE, derive(kind, password, salt, ROUNDS))));
        } catch (GeneralSecurityException e) {
            throw new Refused("failed");
        }
        next.setProperty("kind", kind);
        next.setProperty("rounds", String.valueOf(ROUNDS));
        next.setProperty("salt", hex(salt));
        next.setProperty("minutes", String.valueOf(minutes));
        next.setProperty("biometric", String.valueOf(biometric));
        synchronized (this) {
            store(file, next);
            cfg = next;
            begin();
        }
        synchronized (guess) { tries.delete(); }
    }

    /* ---------------------------------------------------------------- the password */

    /** Every try is counted before it is looked at, so that ending the app in between saves none. */
    private void check(String password) throws Refused {
        synchronized (guess) {
            Properties now;
            synchronized (this) { now = cfg; }
            if (now == null) throw new Refused("is_off");
            byte[] key = key();      // no answer from the Keystore is no wrong try
            Properties t = new Properties();
            if (tries.exists()) try { t = read(tries); } catch (IOException | IllegalArgumentException ignored) { /* counts from the start */ }
            int failed = number(t, "failed", 0);
            long pause = Math.min(MAX_WAIT_MS, number(t, "pause", 0)), at = longer(t, "at"), time = clock.now();
            if (time < at) {      // the phone was started again: the pause begins again, once
                at = time;
                t.setProperty("at", String.valueOf(at));
                store(tries, t);
            }
            long left = at + pause - time;
            if (pause > 0 && left > 0) throw new Refused("wait", (left + 999) / 1000);
            failed++;
            t.setProperty("failed", String.valueOf(failed));
            t.setProperty("pause", String.valueOf(failed < FREE_TRIES ? 0 : Math.min(FIRST_WAIT_MS << Math.min(failed - FREE_TRIES, 10), MAX_WAIT_MS)));
            t.setProperty("at", String.valueOf(time));
            store(tries, t);
            if (!fits(password, now, key)) throw new Refused("wrong");
            tries.delete();
        }
    }

    private static boolean fits(String password, Properties cfg, byte[] key) {
        try {
            if (password.length() > MAX_LENGTH) return false;
            byte[] wanted = SealedBox.open(key, PURPOSE, bytes(cfg.getProperty("hash", "")));
            byte[] got = derive(cfg.getProperty("kind", ""), password, bytes(cfg.getProperty("salt", "")), number(cfg, "rounds", 0));
            return MessageDigest.isEqual(wanted, got);
        } catch (GeneralSecurityException | IllegalArgumentException e) {
            return false;
        }
    }

    private static void length(String password) throws Refused {
        if (password.codePointCount(0, password.length()) < MIN_LENGTH || password.length() > MAX_LENGTH) throw new Refused("length", MIN_LENGTH);
    }

    private byte[] key() throws Refused {
        try { return keys.get(); } catch (DataKey.Problem e) { throw new Refused("key_" + e.code()); }
    }

    /** Android 7 knows only the older one. */
    private static String kind() {
        try { return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").getAlgorithm(); } catch (GeneralSecurityException e) { return "PBKDF2WithHmacSHA1"; }
    }

    private static byte[] derive(String kind, String password, byte[] salt, int rounds) throws GeneralSecurityException {
        char[] text = Normalizer.normalize(password, Normalizer.Form.NFC).toCharArray();
        PBEKeySpec spec = new PBEKeySpec(text, salt, rounds, 256);
        try { return SecretKeyFactory.getInstance(kind).generateSecret(spec).getEncoded(); } finally { spec.clearPassword(); Arrays.fill(text, '\0'); }
    }

    /* ---------------------------------------------------------------- files */

    private static boolean known(int n) {
        for (int m : MINUTES) if (m == n) return true;
        return false;
    }

    private static int number(Properties p, String name, int other) { try { return Integer.parseInt(p.getProperty(name, "")); } catch (NumberFormatException e) { return other; } }

    private static long longer(Properties p, String name) { try { return Long.parseLong(p.getProperty(name, "")); } catch (NumberFormatException e) { return 0; } }

    private static Properties read(File f) throws IOException {
        Properties p = new Properties();
        p.load(new ByteArrayInputStream(DataKey.read(f)));
        return p;
    }

    private static void store(File f, Properties p) throws Refused {
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            p.store(out, null);
            DataKey.replace(f, out.toByteArray());
        } catch (IOException e) {
            throw new Refused("failed");
        }
    }

    private static String hex(byte[] data) {
        StringBuilder s = new StringBuilder();
        for (byte b : data) s.append(Character.forDigit((b >> 4) & 15, 16)).append(Character.forDigit(b & 15, 16));
        return s.toString();
    }

    private static byte[] bytes(String hex) {
        byte[] out = new byte[hex.length() / 2];
        for (int i = 0; i < out.length; i++) out[i] = (byte) Integer.parseInt(hex.substring(2 * i, 2 * i + 2), 16);
        return out;
    }
}
