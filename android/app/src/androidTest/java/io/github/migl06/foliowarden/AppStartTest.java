package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.webkit.WebView;

import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.util.ArrayList;
import java.util.concurrent.CancellationException;

import computer.iroh.SecretKey;

@RunWith(AndroidJUnit4.class)
public class AppStartTest {
    @Before public void fresh() throws Exception { Phone.fresh(); }

    @Test
    public void theAppStartsAndShowsItsInterface() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView web = Phone.page(app);
            Phone.untilJs(web, Phone.OPEN);
            Phone.untilJs(web, "document.querySelector('main').innerText.trim().length > 0");
            assertEquals("false", Phone.js(web, Phone.LOCKED));
            assertEquals("\"https://localhost\"", Phone.js(web, "location.origin"));
            app.onActivity(a -> assertEquals("dark behind the bars, also in the light mode of the phone",
                    Color.parseColor("#020617"), ((ColorDrawable) a.getWindow().getDecorView().getBackground()).getColor()));
        }
    }

    @Test
    public void irohLoadsAndRefusesABrokenAddress() throws Exception {
        assertEquals(32, SecretKey.Companion.generate().toBytes().length);
        // starts an endpoint with the key of this phone, then fails at the address of the PC
        Exception e = assertThrows(Exception.class, () -> IrohSync.exchange(Phone.ctx(), "not a key", "", new ArrayList<>(), "{}"));
        assertFalse(String.valueOf(e), e instanceof CancellationException);      // a timeout
        assertTrue(SealedBox.is(DataKey.read(IrohSync.keyFile(Phone.ctx()))));
    }
}
