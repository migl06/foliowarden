package io.github.migl06.foliowarden;

import android.app.Activity;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.Message;
import android.os.Messenger;
import android.os.ParcelFileDescriptor;
import android.os.Process;
import android.os.RemoteException;

import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * The app's end of the connection to the broker's window, which runs in a process of its own (BrokerActivity). The window binds to
 * this service; that also keeps the app awake while the window covers it. Not exported, so no other app gets here.
 * Everything static belongs to the process of the app. The fields are used on its main thread only.
 */
public class BrokerLink extends Service {
    interface Done { void done(String value, String error); }

    /** From the window. */
    static final int HELLO = 1, STARTED = 2, READY = 3, FAILED = 4, STATE = 5, CAPTURE = 6, USED = 7, ANSWER = 8, CLOSED = 9;
    /** To the window. */
    static final int SHOW = 20, CLOSE = 21, EVAL = 22, LOAD = 23, STATUS = 24;

    private static final long OPEN_MS = 45_000, END_MS = 3_000;
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final ExecutorService CLEANING = Executors.newSingleThreadExecutor();      // one after the other: never below a new window
    private static Context app;
    private static Window now;

    private static final class Window {
        final String token = UUID.randomUUID().toString();
        final Map<Integer, Done> waiting = new HashMap<>();
        Done opening;
        Messenger to;
        BrokerProxy proxy;      // only on the thread of CLEANING, and read once it is there
        String url = "";
        boolean loading = true;
        int last;
    }

    private static final Messenger IN = new Messenger(new Handler(Looper.getMainLooper()) {
        @Override public void handleMessage(Message m) { if (m.sendingUid == Process.myUid()) received(m); }
    });

    @Override public IBinder onBind(Intent i) { app = getApplicationContext(); return IN.getBinder(); }

    /* ---------------------------------------------------------------- what the app asks for; any thread */

    /** Answers once the first page loads, or with an error: closed, host, no_guard. */
    static void open(Activity from, Intent window, Done done) {
        MAIN.post(() -> {
            app = from.getApplicationContext();
            if (AppLock.of(app).locked()) { done.done(null, "closed"); return; }
            Window before = now, w = now = new Window();
            w.opening = done;
            if (before != null) { send(before, CLOSE, null); drop(before, "closed"); CLEANING.execute(() -> stop(before)); }      // a second open() replaces the window, as on the PC
            PageHosts named = new PageHosts(BrokerActivity.list(window, "hosts"), BrokerActivity.list(window, "resources"));
            CLEANING.execute(() -> {
                if (BrokerData.wipe(app, END_MS)) {
                    try { w.proxy = new BrokerProxy(named); } catch (IOException e) { android.util.Log.w("BrokerLink", "no proxy", e); }
                }
                MAIN.post(() -> {
                    if (now != w) return;
                    if (w.proxy == null) { ended(w, "no_guard"); return; }
                    try { from.startActivity(window.putExtra("token", w.token)); } catch (RuntimeException e) { ended(w, "closed"); }
                });
            });
            MAIN.postDelayed(() -> { if (now == w && w.opening != null) { send(w, CLOSE, null); ended(w, "no_guard"); } }, OPEN_MS);
        });
    }

    interface State { void is(boolean open, String url, boolean loading); }

    static void state(State s) {
        MAIN.post(() -> { if (now == null) s.is(false, "", false); else s.is(true, now.url, now.loading); });
    }

    static void eval(String script, Done done) { ask(EVAL, script, done); }

    static void load(String url, Done done) { ask(LOAD, url, done); }

    static void status(String text) {
        MAIN.post(() -> {
            Bundle b = new Bundle();
            b.putString("text", text.substring(0, Math.min(text.length(), 1000)));
            if (now != null) send(now, STATUS, b);
        });
    }

    /** Also when the app was locked: its window for the broker must not stay open. */
    static void close() {
        MAIN.post(() -> {
            Window w = now;
            if (w == null) return;
            send(w, CLOSE, null);
            // not there yet: it is turned away when it says hello. Or it hangs: then its process is ended
            if (w.to == null) ended(w, "closed"); else MAIN.postDelayed(() -> ended(w, "closed"), END_MS);
        });
    }

    /** At the start of the app: a window whose app is gone, and what it left behind. */
    static void clean(Context ctx) {
        Context c = ctx.getApplicationContext();
        CLEANING.execute(() -> BrokerData.wipe(c, 0));
    }

    /* ---------------------------------------------------------------- the connection */

    private static void ask(int what, String text, Done done) {
        MAIN.post(() -> {
            Window w = now;
            if (w == null || w.to == null) { done.done(null, "closed"); return; }
            int id = ++w.last;
            w.waiting.put(id, done);
            ParcelFileDescriptor pipe = null;
            try {
                pipe = PipeText.write(text);
                Bundle b = new Bundle();
                b.putInt("id", id);
                b.putParcelable("pipe", pipe);
                if (!send(w, what, b)) answer(w, id, null, "closed");
            } catch (IOException e) {
                answer(w, id, null, "failed");
            } finally {
                PipeText.close(pipe);
            }
        });
    }

    private static boolean send(Window w, int what, Bundle data) { return w.to != null && send(w.to, what, data); }

    static boolean send(Messenger to, int what, Bundle data) {
        Message m = Message.obtain(null, what);
        if (data != null) m.setData(data);
        try { to.send(m); return true; } catch (RemoteException e) { return false; }
    }

    private static void answer(Window w, int id, String value, String error) {
        Done d = w.waiting.remove(id);
        if (d != null) d.done(value, error);
    }

    private static void received(Message m) {
        Bundle b = m.getData();
        b.setClassLoader(BrokerLink.class.getClassLoader());
        Window w = now;
        if (w == null || !w.token.equals(b.getString("token"))) {
            PipeText.close(b.getParcelable("pipe"));
            if (m.what == HELLO && m.replyTo != null) send(m.replyTo, CLOSE, null);
            return;
        }
        switch (m.what) {
            case HELLO:
                w.to = m.replyTo;
                try { w.to.getBinder().linkToDeath(() -> MAIN.post(() -> ended(w, "closed")), 0); } catch (RemoteException e) { ended(w, "closed"); return; }
                // falls through
            case STARTED: if (AppLock.of(app).locked()) send(w, CLOSE, null); else send(w, SHOW, way(w.proxy)); break;
            case READY: Done d = w.opening; w.opening = null; if (d != null) d.done(null, null); break;
            case FAILED: ended(w, b.getString("error", "closed")); break;
            case STATE: w.url = b.getString("url", ""); w.loading = b.getBoolean("loading"); break;
            case CAPTURE: DepotNativePlugin.onBrokerCapture(); break;
            case USED: AppLock.of(app).used(); break;
            case ANSWER:
                int id = b.getInt("id");
                String error = b.getString("error");
                ParcelFileDescriptor pipe = b.getParcelable("pipe");
                if (pipe == null) { answer(w, id, null, error); break; }
                PipeText.IO.execute(() -> {
                    String[] got = {null, null};
                    try { got[0] = PipeText.read(pipe); } catch (IOException | OutOfMemoryError e) { got[1] = "failed"; }
                    MAIN.post(() -> answer(w, id, got[0], got[1]));
                });
                break;
            case CLOSED: ended(w, "closed"); break;
            default: break;
        }
    }

    /** How the window gets to its proxy. */
    private static Bundle way(BrokerProxy proxy) {
        Bundle b = new Bundle();
        b.putInt("port", proxy.port());
        b.putString("password", proxy.password);
        b.putString("realm", proxy.realm);
        return b;
    }

    /** On the thread of CLEANING: there the proxy was made before, if at all. */
    private static void stop(Window w) { if (w.proxy != null) w.proxy.stop(); }

    /** Whoever still waits for this window gets an answer. */
    private static void drop(Window w, String error) {
        List<Done> all = new ArrayList<>(w.waiting.values());
        w.waiting.clear();
        if (w.opening != null) all.add(w.opening);
        w.opening = null;
        for (Done d : all) d.done(null, error);
    }

    /** Closed, failed or killed. Once per window, and only for the one that counts. */
    private static void ended(Window w, String error) {
        if (now != w) return;
        now = null;
        drop(w, error);
        DepotNativePlugin.onBrokerClosed();
        CLEANING.execute(() -> { stop(w); BrokerData.wipe(app, END_MS); });
    }
}
