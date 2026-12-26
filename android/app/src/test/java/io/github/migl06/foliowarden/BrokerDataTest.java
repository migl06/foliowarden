package io.github.migl06.foliowarden;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class BrokerDataTest {
    @Test
    public void theStorageOfTheAppIsNeverAmongTheHostsToClean() {
        for (String host : new String[]{"localhost", "LOCALHOST", "app.localhost", "", null, "broker.example/x", "x'y.example"}) assertFalse(BrokerData.foreign(host));
        assertTrue(BrokerData.foreign("broker.example"));
        assertTrue(BrokerData.foreign("www.Broker.example"));
    }
}
