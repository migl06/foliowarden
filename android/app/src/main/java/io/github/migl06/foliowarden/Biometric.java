package io.github.migl06.foliowarden;

import android.app.Activity;
import android.content.Context;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.os.Build;
import android.os.CancellationSignal;

import java.util.function.Consumer;

/** Fingerprint or face instead of the app's password (AppLock.java). Android's own window asks; offered from Android 10 on. */
final class Biometric {
    static final String OK = "ok", INTERRUPTED = "interrupted", NO = "no";

    private Biometric() {}

    /** Whether the phone has it and the user has set it up. */
    static boolean available(Context ctx) {
        if (Build.VERSION.SDK_INT < 29) return false;
        BiometricManager m = ctx.getSystemService(BiometricManager.class);
        if (m == null) return false;
        return (Build.VERSION.SDK_INT >= 30 ? m.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_WEAK) : m.canAuthenticate())
                == BiometricManager.BIOMETRIC_SUCCESS;
    }

    /** On the main thread. done gets OK, INTERRUPTED (the window went away by itself, for example with the screen) or NO. */
    static void ask(Activity a, String title, String cancel, Consumer<String> done) {
        if (!available(a)) { done.accept(NO); return; }
        BiometricPrompt.Builder b = new BiometricPrompt.Builder(a).setTitle(title).setConfirmationRequired(false)
                .setNegativeButton(cancel, a.getMainExecutor(), (dialog, which) -> done.accept(NO));
        if (Build.VERSION.SDK_INT >= 30) b.setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_WEAK);
        b.build().authenticate(new CancellationSignal(), a.getMainExecutor(), new BiometricPrompt.AuthenticationCallback() {
            @Override public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) { done.accept(OK); }
            @Override public void onAuthenticationError(int code, CharSequence text) {
                done.accept(code == BiometricPrompt.BIOMETRIC_ERROR_CANCELED ? INTERRUPTED : NO);
            }
        });
    }
}
