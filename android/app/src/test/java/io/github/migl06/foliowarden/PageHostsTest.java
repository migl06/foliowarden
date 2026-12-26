package io.github.migl06.foliowarden;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import java.util.Collections;

public class PageHostsTest {
    private final PageHosts h = new PageHosts(Collections.singletonList("broker.example"), Collections.singletonList("cdn.example"));

    @Test
    public void onlyHttpsToNamedHosts() {
        assertTrue(h.page("https", "broker.example", -1, null));
        assertTrue(h.part("https", "WWW.Broker.example", 443, null));
        for (String bad : new String[]{"evil.example", "evilbroker.example", "broker.example.evil.example", "", null}) {
            assertFalse(h.page("https", bad, -1, null));
            assertFalse(h.part("https", bad, -1, null));
        }
        assertFalse(h.part("http", "broker.example", -1, null));
        assertFalse(h.part("https", "broker.example", 8443, null));
        assertFalse(h.part("https", "broker.example", -1, "x"));
        assertFalse(h.part("file", "", -1, null));
        assertFalse(h.part("content", "broker.example", -1, null));
    }

    @Test
    public void resourcesAreNoPages() {
        assertTrue(h.part("https", "a.cdn.example", -1, null));
        assertFalse(h.page("https", "cdn.example", -1, null));
        assertTrue(h.part("blob", null, -1, null));
        assertFalse(h.page("data", null, -1, null));
    }
}
