package io.github.migl06.foliowarden;

import android.Manifest;
import android.app.Activity;
import android.content.ContentValues;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;

import androidx.work.Data;
import androidx.work.OneTimeWorkRequest;
import androidx.work.WorkManager;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;

import java.util.HashMap;
import java.util.Iterator;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

@CapacitorPlugin(name = "DepotNative", permissions = {
        @Permission(strings = {Manifest.permission.POST_NOTIFICATIONS}, alias = "notifications"),
        @Permission(strings = {Manifest.permission.CAMERA}, alias = "camera")
})
public class DepotNativePlugin extends Plugin {
    private final ExecutorService io = Executors.newFixedThreadPool(6);
    private static DepotNativePlugin instance;

    @Override
    public void load() { instance = this; }

    static void onBrokerCapture() {
        if (instance != null) instance.notifyListeners("brokerCapture", new JSObject());
    }

    static void onBrokerClosed() {
        if (instance != null) instance.notifyListeners("brokerClosed", new JSObject());
    }

    /* ------------------------------------------------------------ sync with the PC (iroh, see IrohSync.kt) */

    /** Shown in the PC's list of paired devices. */
    @PluginMethod
    public void deviceInfo(PluginCall call) {
        String name = android.provider.Settings.Global.getString(getContext().getContentResolver(), "device_name");
        if (name == null || name.isEmpty()) name = android.os.Build.MODEL;
        JSObject ret = new JSObject();
        ret.put("name", name);
        ret.put("os", "android");
        ret.put("form", getContext().getResources().getConfiguration().smallestScreenWidthDp >= 600 ? "tablet" : "phone");
        call.resolve(ret);
    }

    @PluginMethod
    public void pcSync(PluginCall call) {
        String id = call.getString("id");
        String relay = call.getString("relay", "");
        String request = call.getString("request");
        if (id == null || request == null) { call.reject(Texts.get(getContext(), "pair_data_missing", R.string.native_pair_data_missing)); return; }
        java.util.List<String> addrs = new java.util.ArrayList<>();
        com.getcapacitor.JSArray list = call.getArray("addrs", new com.getcapacitor.JSArray());
        for (int i = 0; i < list.length(); i++) addrs.add(list.optString(i));
        io.execute(() -> {
            try {
                JSObject ret = new JSObject();
                ret.put("body", IrohSync.exchange(getContext(), id, relay, addrs, request));
                call.resolve(ret);
            } catch (Exception e) {
                android.util.Log.w("IrohSync", e);
                call.reject(Texts.get(getContext(), "pc_unreachable", R.string.native_pc_unreachable).replace("{error}", String.valueOf(e.getMessage())));
            }
        });
    }

    /* ------------------------------------------------------------ key for the data on this phone (see DataKey.java) */

    /** {key, id} for frontend/src/local/vault.js, or {problem: "lost" | "unavailable"}. */
    static JSObject keyAnswer(android.content.Context ctx) {
        JSObject ret = new JSObject();
        try {
            byte[] key = DataKey.of(ctx).getNow();
            ret.put("id", DataKey.id(key));
            ret.put("key", android.util.Base64.encodeToString(key, android.util.Base64.NO_WRAP));
        } catch (DataKey.Problem e) {
            android.util.Log.w("DataKey", e);
            ret.put("problem", e.code());
        }
        return ret;
    }

    @PluginMethod
    public void dataKey(PluginCall call) { io.execute(() -> call.resolve(keyAnswer(getContext()))); }

    /** The user starts over because the old key is gone: new key, new identity for the PC, empty widget. */
    @PluginMethod
    public void resetDataKey(PluginCall call) {
        io.execute(() -> {
            try {
                DataKey.of(getContext()).reset();
                PhoneIdentity.forget(IrohSync.keyFile(getContext()));
                WidgetData.forget(getContext());
                DepotWidget.renderAll(getContext());
                call.resolve();
            } catch (Exception e) {
                android.util.Log.w("DataKey", e);
                call.reject(String.valueOf(e.getMessage()));
            }
        });
    }

    /* ------------------------------------------------------------ the optional password (see AppLock.java) */

    private JSObject lockView() {
        AppLock lock = AppLock.of(getContext());
        boolean locked = lock.locked(), possible = Biometric.available(getContext());
        long left = lock.remaining();
        if (!locked) lock.pageShows(true);
        if (getActivity() instanceof MainActivity) { MainActivity a = (MainActivity) getActivity(); a.runOnUiThread(a::uncover); }
        JSObject ret = new JSObject();
        ret.put("on", lock.on());
        ret.put("locked", locked);
        ret.put("minutes", lock.minutes());
        ret.put("remaining", locked || left < 0 ? org.json.JSONObject.NULL : left / 1000.0);
        com.getcapacitor.JSArray choices = new com.getcapacitor.JSArray();
        for (int n : AppLock.MINUTES) choices.put(n);
        ret.put("choices", choices);
        ret.put("biometric", lock.biometric() && possible);
        ret.put("biometric_possible", possible);
        return ret;
    }

    /** What goes with every change: screen, widget. */
    private void lockChanged() {
        Activity a = getActivity();
        if (a != null) a.runOnUiThread(() -> MainActivity.keepSecret(a));
        DepotWidget.renderAll(getContext());
    }

    /** {view} or {error, seconds}; the texts are in frontend/src/local/lock.js. */
    @PluginMethod
    public void appLock(PluginCall call) {
        AppLock lock = AppLock.of(getContext());
        String password = call.getString("password", ""), action = call.getString("action", "state");
        io.execute(() -> {
            JSObject ret = new JSObject();
            try {
                switch (action) {
                    case "on": lock.turnOn(password); lockChanged(); break;
                    case "off": lock.turnOff(password); lockChanged(); break;
                    case "login": lock.login(password); break;
                    case "password": lock.change(call.getString("old", ""), password); break;
                    case "minutes": lock.setMinutes(call.getInt("minutes", -1)); break;
                    case "activity": lock.used(); break;
                    case "now": lock.lock(); BrokerActivity.closeForLock(); break;
                    case "fetch": lock.fetching(true); break;
                    case "fetched": lock.fetching(false); break;
                    default: break;
                }
                ret.put("view", lockView());
            } catch (AppLock.Refused e) {
                ret.put("error", e.code);
                ret.put("seconds", e.seconds);
            }
            call.resolve(ret);
        });
    }

    /** Asks for fingerprint or face: to open the app, or with "use" to allow that from now on. "use": false switches it off. */
    @PluginMethod
    public void appLockBiometric(PluginCall call) {
        AppLock lock = AppLock.of(getContext());
        Boolean use = call.getBoolean("use");
        Activity a = getActivity();
        java.util.function.Consumer<String> done = answer -> {
            JSObject ret = new JSObject();
            try {
                if (Boolean.FALSE.equals(use)) lock.setBiometric(false);
                else if (answer.equals(Biometric.OK) && use != null) lock.setBiometric(true);
                else if (answer.equals(Biometric.OK)) lock.recognised();
                ret.put("answer", answer);
                ret.put("view", lockView());
            } catch (AppLock.Refused e) {
                ret.put("error", e.code);
            }
            call.resolve(ret);
        };
        if (Boolean.FALSE.equals(use)) { done.accept(Biometric.OK); return; }
        if (a == null || use == null && !lock.biometric()) { done.accept(Biometric.NO); return; }
        a.runOnUiThread(() -> Biometric.ask(a, call.getString("title", ""), call.getString("cancel", ""), done));
    }

    /** Password forgotten: Android removes everything the app has stored, the password last of all, and ends it. */
    @PluginMethod
    public void appLockForget(PluginCall call) {
        android.app.ActivityManager m = (android.app.ActivityManager) getContext().getSystemService(android.content.Context.ACTIVITY_SERVICE);
        if (m == null || !m.clearApplicationUserData()) call.reject("not deleted"); else call.resolve();
    }

    /* ------------------------------------------------------------ files */

    @PluginMethod
    public void saveFile(PluginCall call) {
        String name = call.getString("name", getContext().getString(R.string.app_name) + ".json");
        String mime = call.getString("mime", "application/json");
        byte[] bytes = call.getString("content", "").getBytes(StandardCharsets.UTF_8);
        io.execute(() -> {
            try {
                String path;
                if (Build.VERSION.SDK_INT >= 29) {
                    ContentValues v = new ContentValues();
                    v.put(MediaStore.Downloads.DISPLAY_NAME, name);
                    v.put(MediaStore.Downloads.MIME_TYPE, mime);
                    v.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
                    Uri uri = getContext().getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                    try (OutputStream os = getContext().getContentResolver().openOutputStream(uri)) { os.write(bytes); }
                    path = "Download/" + name;
                } else {
                    File f = new File(getContext().getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), name);
                    try (FileOutputStream os = new FileOutputStream(f)) { os.write(bytes); }
                    path = f.getAbsolutePath();
                }
                JSObject ret = new JSObject();
                ret.put("path", path);
                call.resolve(ret);
            } catch (Exception e) {
                call.reject(String.valueOf(e.getMessage()));
            }
        });
    }

    /* ------------------------------------------------------------ background analysis */

    @PluginMethod
    public void scheduleBackground(PluginCall call) {
        BackgroundJob.schedule(getContext(), call.getBoolean("enabled", true), call.getLong("nextRunAt", 0L));
        call.resolve();
    }

    /** Runs the background job once right now (for testing). */
    @PluginMethod
    public void runBackgroundNow(PluginCall call) {
        OneTimeWorkRequest req = new OneTimeWorkRequest.Builder(BackgroundJob.class)
                .setInputData(new Data.Builder().putBoolean("force", true).build()).build();
        WorkManager.getInstance(getContext()).enqueue(req);
        call.resolve();
    }

    @PluginMethod
    public void backgroundInfo(PluginCall call) {
        android.content.SharedPreferences sp = getContext().getSharedPreferences(BackgroundJob.PREFS, android.content.Context.MODE_PRIVATE);
        JSObject ret = new JSObject();
        ret.put("enabled", sp.getBoolean("enabled", false));
        ret.put("nextRunAt", sp.getLong("nextRunAt", 0));
        ret.put("lastRun", sp.getLong("lastRun", 0));
        call.resolve(ret);
    }

    /* ------------------------------------------------------------ broker login window */

    @PluginMethod
    public void brokerOpen(PluginCall call) {
        Intent i = new Intent(getContext(), BrokerActivity.class);
        i.putExtra("url", call.getString("url"));
        i.putExtra("title", call.getString("title", Texts.get(getContext(), "sign_in", R.string.native_sign_in)));
        i.putExtra("capture", call.getBoolean("capture", false));
        for (String key : new String[]{"hosts", "resources"}) {
            java.util.ArrayList<String> list = new java.util.ArrayList<>();
            com.getcapacitor.JSArray named = call.getArray(key, new com.getcapacitor.JSArray());
            for (int n = 0; n < named.length(); n++) list.add(named.optString(n));
            i.putStringArrayListExtra(key, list);
        }
        getActivity().startActivity(i);
        call.resolve();
    }

    @PluginMethod
    public void brokerState(PluginCall call) {
        BrokerActivity a = BrokerActivity.current;
        JSObject ret = new JSObject();
        ret.put("open", a != null);
        ret.put("url", a != null ? a.lastUrl : "");
        ret.put("loading", a != null && a.pageLoading);
        call.resolve(ret);
    }

    /** Evaluates JavaScript in the broker page; resolves with the JSON-encoded result. */
    @PluginMethod
    public void brokerEval(PluginCall call) {
        BrokerActivity a = BrokerActivity.current;
        if (a == null) { call.reject("closed"); return; }
        String script = call.getString("script", "null");
        a.runOnUiThread(() -> {
            if (a.web == null) { call.reject("closed"); return; }
            if (!a.allowed(a.web.getUrl())) { call.reject("host"); return; }
            a.web.evaluateJavascript(script, v -> {
                JSObject ret = new JSObject();
                ret.put("json", v);
                call.resolve(ret);
            });
        });
    }

    @PluginMethod
    public void brokerLoad(PluginCall call) {
        BrokerActivity a = BrokerActivity.current;
        if (a == null) { call.reject("closed"); return; }
        String url = call.getString("url");
        if (!a.allowed(url)) { call.reject("host"); return; }
        a.runOnUiThread(() -> {
            if (a.web == null) { call.reject("closed"); return; }
            a.pageLoading = true;
            a.web.loadUrl(url);
            call.resolve();
        });
    }

    @PluginMethod
    public void brokerStatus(PluginCall call) {
        BrokerActivity a = BrokerActivity.current;
        if (a != null) a.setStatus(call.getString("text", ""));
        call.resolve();
    }

    @PluginMethod
    public void brokerClose(PluginCall call) {
        BrokerActivity a = BrokerActivity.current;
        if (a != null) a.runOnUiThread(a::finish);
        call.resolve();
    }

    /** Native HTTP GET (no CORS). */
    @PluginMethod
    public void httpGet(PluginCall call) {
        String url = call.getString("url");
        JSObject h = call.getObject("headers", new JSObject());
        int timeout = call.getInt("timeoutMs", 20000);
        io.execute(() -> {
            try {
                Map<String, String> headers = new HashMap<>();
                Iterator<String> it = h.keys();
                while (it.hasNext()) { String k = it.next(); headers.put(k, h.getString(k)); }
                Net.Result r = Net.get(url, headers, timeout);
                JSObject ret = new JSObject();
                ret.put("status", r.status);
                ret.put("body", r.body);
                call.resolve(ret);
            } catch (Exception e) {
                call.reject(String.valueOf(e.getMessage()));
            }
        });
    }

    /** Native JSON POST (no CORS / mixed-content limits), used for the phone -> PC sync. */
    @PluginMethod
    public void httpPost(PluginCall call) {
        String url = call.getString("url");
        String body = call.getString("body", "{}");
        int timeout = call.getInt("timeoutMs", 20000);
        io.execute(() -> {
            try {
                Net.Result r = Net.postJson(url, body, timeout);
                JSObject ret = new JSObject();
                ret.put("status", r.status);
                ret.put("body", r.body);
                call.resolve(ret);
            } catch (Exception e) {
                call.reject(String.valueOf(e.getMessage()));
            }
        });
    }

    /** Home-screen widget: store the latest depot snapshot (JSON) and redraw all widgets. */
    @PluginMethod
    public void updateWidget(PluginCall call) {
        DepotWidget.save(getContext(), call.getString("data", "{}"));
        call.resolve();
    }

    /** Loads the URL in an invisible WebView (Chrome network stack) and returns the page text. */
    @PluginMethod
    public void webGet(PluginCall call) {
        HiddenWeb.get(getContext(), call.getString("url"), call.getInt("timeoutMs", 25000), (status, body, error) -> {
            if (error != null) { call.reject(error); return; }
            JSObject ret = new JSObject();
            ret.put("status", status);
            ret.put("body", body);
            call.resolve(ret);
        });
    }

    @PluginMethod
    public void notify(PluginCall call) {
        boolean ok = Notifier.show(getContext(), call.getInt("id", (int) (System.currentTimeMillis() % 100000)),
                call.getString("title", getContext().getString(R.string.app_name)), call.getString("body", ""), call.getBoolean("important", true));
        JSObject ret = new JSObject();
        ret.put("shown", ok);
        call.resolve(ret);
    }

    @PluginMethod
    public void requestNotificationPermission(PluginCall call) {
        if (Build.VERSION.SDK_INT < 33 || getPermissionState("notifications") == PermissionState.GRANTED) {
            JSObject ret = new JSObject();
            ret.put("granted", true);
            call.resolve(ret);
            return;
        }
        requestPermissionForAlias("notifications", call, "notifPermCallback");
    }

    @PermissionCallback
    private void notifPermCallback(PluginCall call) {
        JSObject ret = new JSObject();
        ret.put("granted", getPermissionState("notifications") == PermissionState.GRANTED);
        call.resolve(ret);
    }

    @PluginMethod
    public void requestCameraPermission(PluginCall call) {
        if (getPermissionState("camera") == PermissionState.GRANTED) {
            JSObject ret = new JSObject();
            ret.put("granted", true);
            call.resolve(ret);
            return;
        }
        requestPermissionForAlias("camera", call, "cameraPermCallback");
    }

    @PermissionCallback
    private void cameraPermCallback(PluginCall call) {
        JSObject ret = new JSObject();
        ret.put("granted", getPermissionState("camera") == PermissionState.GRANTED);
        call.resolve(ret);
    }
}

