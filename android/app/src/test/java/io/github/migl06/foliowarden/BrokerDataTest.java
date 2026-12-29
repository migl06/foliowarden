package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;

import java.io.File;
import java.nio.file.Files;
import java.util.Collections;

public class BrokerDataTest {
    @Rule public final TemporaryFolder tmp = new TemporaryFolder();

    @Test
    public void onlyTheFoldersOfTheWindowAreDeletedAndNoLinkIsFollowed() throws Exception {
        File data = tmp.newFolder("data"), cache = tmp.newFolder("data", "cache");
        for (String name : new String[]{"app_webview", "app_webview_other", "files_broker", "app_webview_broker_x", "databases"}) assertTrue(new File(data, name).mkdir());
        File kept = new File(data, "app_webview/IndexedDB"), own = new File(data, "app_webview_broker/Default");
        assertTrue(kept.createNewFile() && own.mkdirs() && new File(own, "Cookies").createNewFile());
        Files.createSymbolicLink(new File(own, "link").toPath(), kept.getParentFile().toPath());
        assertEquals(Collections.singletonList(own.getParentFile()), BrokerData.folders(data, cache));
        assertTrue(BrokerData.delete(own.getParentFile()));
        assertFalse(own.getParentFile().exists());
        assertTrue(kept.exists());
        assertTrue("already gone", BrokerData.delete(own));
        assertTrue(BrokerData.folders(data, new File(data, "missing")).isEmpty());
    }

    @Test
    public void theStorageOfTheAppIsNeverAmongTheHostsToClean() {
        for (String host : new String[]{"localhost", "LOCALHOST", "app.localhost", "", null, "broker.example/x", "x'y.example"}) assertFalse(BrokerData.foreign(host));
        assertTrue(BrokerData.foreign("broker.example"));
        assertTrue(BrokerData.foreign("www.Broker.example"));
    }
}
