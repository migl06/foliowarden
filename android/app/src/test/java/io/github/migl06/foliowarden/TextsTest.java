package io.github.migl06.foliowarden;

import static org.junit.Assert.assertArrayEquals;

import org.junit.Test;

public class TextsTest {
    /** Amount, sign, then the number and what goes below it. */
    @Test
    public void theUnitGoesBelowTheNumber() {
        String[][] all = {
            {"12.345 €", "€", "12.345", "€", "€"}, {"1,2\u00a0Mio. €", "€", "1,2", "Mio. €", "Mio."}, {"€1.23M", "€", "€1.23M", "", ""},
            {"1,2 Mio. CHF", "CHF", "1,2", "Mio. CHF", "Mio."}, {"120.000 zł", "zł", "120.000", "zł", "zł"}, {"12 k $US", "$US", "12", "k $US", "k"},
            {"CHF 1.23M", "CHF", "1.23M", "CHF", "CHF"}, {"US$120K", "US$", "US$120K", "", ""}, {"JP¥1.2M", "JP¥", "JP¥1.2M", "", ""},
            {"-CHF 5", "CHF", "-CHF 5", "", ""}, {"–", "€", "–", "", ""}, {"", "€", "", "", ""}, {"CHF", "CHF", "CHF", "", ""},
        };
        for (String[] c : all) assertArrayEquals(c[0], new String[]{c[2], c[3], c[4]}, Texts.split(c[0], c[1]));
    }
}
