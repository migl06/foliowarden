package io.github.migl06.foliowarden;

import static org.junit.Assert.assertTrue;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import org.junit.Test;

/** Every module of the release APK is in the overview of licences. build.gradle hands over the resolved list. */
public class LicensesTest {
    @Test
    public void everyModuleOfTheApkIsListed() throws Exception {
        String overview = new String(Files.readAllBytes(Paths.get(System.getProperty("licensesFile"))), StandardCharsets.UTF_8);
        String[] modules = System.getProperty("runtimeModules").split(",");
        assertTrue("no dependencies handed over", modules.length > 10);
        StringBuilder missing = new StringBuilder();
        for (String module : modules) {
            String[] m = module.split(":");
            String part = "\"name\":\"" + m[0] + ":" + m[1] + "\",\"version\":\"" + m[2] + "\"";
            if (!overview.contains(part)) missing.append(' ').append(module);
        }
        assertTrue("run python3 tools/licenses.py, missing:" + missing, missing.length() == 0);
    }
}
