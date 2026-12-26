package io.github.migl06.foliowarden;

import java.util.List;
import java.util.Locale;

/** What the broker's window may reach (the PC's side: backend/plugin_net.py): pages only from hosts, their parts also from resources. */
final class PageHosts {
    private final List<String> hosts, resources;

    PageHosts(List<String> hosts, List<String> resources) {
        this.hosts = hosts;
        this.resources = resources;
    }

    /** Only https to a host the plugin named in its manifest, or below it. */
    boolean page(String scheme, String host, int port, String user) {
        return encrypted(scheme, port, user) && named(host, hosts);
    }

    boolean part(String scheme, String host, int port, String user) {
        if ("data".equals(scheme) || "blob".equals(scheme) || "about".equals(scheme)) return true;      // nothing leaves the phone
        return encrypted(scheme, port, user) && (named(host, hosts) || named(host, resources));
    }

    private static boolean encrypted(String scheme, int port, String user) {
        return "https".equals(scheme) && (port == -1 || port == 443) && user == null;
    }

    private static boolean named(String host, List<String> list) {
        String name = host == null ? "" : host.toLowerCase(Locale.ROOT);
        for (String h : list) if (name.equals(h) || name.endsWith("." + h)) return true;
        return false;
    }
}
