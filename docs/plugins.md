# Plugins

FolioWarden contains no broker itself. A plugin reads one broker, and everyone installs the ones they need in the app under
**Sync → Connect a bank or broker**, on the PC and on the phone.

## How it works

1. The app reads `index.json` of the plugin repository. Its address is `repository` in
   [`frontend/src/plugins/source.json`](../frontend/src/plugins/source.json), as `owner/name` on GitHub:
   `migl06/foliowarden-plugins`. While that repository cannot be reached, the shop says so, and installed plugins keep running.
2. On **Install** it downloads the file of that version from the releases of the repository. The file is kept only if its SHA-256
   is the one in the list, and the checksum is checked again before every run. Updates are offered, never installed on their own.
3. A fetch runs the plugin and stores what it returns: positions and, if the broker shows them, bookings.

### Logo

An entry of `index.json` may name a logo. Without one the app shows the `monogram` of the plugin.

```json
"icon": { "path": "icons/<id>.png", "sha256": "<64 hex characters>" }
```

It must be a PNG of at most 100 KB (100,000 bytes), and `path` must be exactly `icons/<id>.png`. The file is loaded from the
`main` branch of the repository (or from the folder of a local source), and its signature and SHA-256 are checked. A logo that
is missing or does not fit is left out without an error. An installed plugin keeps its logo, so it shows offline too; a changed
logo arrives there with the next version. The app puts it on a light surface.

The number of downloads is the one GitHub counts for the files of the releases.

## What a plugin may do

A plugin is one JavaScript file. It runs in a worker without network, storage or access to the app. It can only ask for these steps:

| Step | What it does |
|---|---|
| `fw.lang`, `fw.platform`, `fw.text({de, en, …})` | language, `pc` or `phone`, a text in the language of the app |
| `fw.status(text, percent)`, `fw.sleep(ms)` | tell the user what happens, wait |
| `fw.ask({title, note, fields})` | a form of the app. Field: `name`, `label`, `hint`, `type` (`text`, `tel`, `password`, `code`, `date`), `value`, `remember` (never for `password` and `code`) |
| `fw.page.open(url, {title, button, visible})` | open the broker's page: a hidden browser on the PC (`visible` shows it), a window on the phone, with a button "Read" if `button` is set |
| `fw.page.load(url)`, `run(fn, …args)`, `fill(selector, value)`, `click(selector)`, `find(selector)` | use that page. `run` executes a function inside it and returns its result. On the phone selectors are plain CSS |
| `fw.page.pressed()` | phone: was "Read" tapped since the last time? |
| `fw.page.document(url, name)` | PC: keep a PDF of the broker in the document folder |
| `fw.fints({url, blz, bic, user, pin})` | PC: holdings over FinTS, the interface of German banks. The app waits for the approval or asks for the TAN |

### Which servers it reaches

The manifest names them, and the shop shows them before the install:

```json
"hosts": ["broker.example"], "resources": ["cdn.example"]
```

`hosts` are the servers whose pages the app opens. `resources` is optional: further servers the broker's page loads parts from
(scripts, pictures, frames, data), never a page of its own. Both include the names below them, and only `https` on port 443
counts. Everything else is refused, so a page that needs a CDN which is not listed may stay incomplete.

| Way out | PC | Phone |
|---|---|---|
| Requests of the page: fetch, pictures, scripts, frames, `sendBeacon` | refused | refused |
| Redirect by a named server to another one | refused | refused by a policy in the page, **with the exceptions below** |
| WebSocket, also in a worker | refused | refused by the same policy, **with the exceptions below** |
| Service worker | switched off | none can be registered; requests of older ones are checked |
| WebRTC, WebTransport | nothing passes | switched off in the page by a script |
| DNS (a name that carries data) | only named hosts are looked up | **not seen** (`dns-prefetch`, `preconnect`) |

On the PC all traffic of the browser runs through a small proxy of the app, which opens connections to the named servers only.
On the phone the app only sees what Android's WebView reports, and that is neither a redirect nor a WebSocket. So a script
([`page_guard.js`](../android/app/src/main/res/raw/page_guard.js)) gives every page and frame a Content Security Policy with the
hosts of the manifest before the page's own scripts run. The browser enforces it, also after a redirect and in workers and
frames the page makes from its own text. The script also switches off WebRTC and the registration of service workers. It has been
tested in a desktop Chromium, not yet in the WebView of a phone or with a real broker.

These gaps stay open on the phone:

- **DNS.** `dns-prefetch` and `preconnect` can look up any name, and a name can carry a little data. No policy covers that.
- **Workers and pages with rules of their own.** A worker whose script comes from a named server follows the policy that server
  sends, not the one of the page. In a pure XML or SVG document the policy cannot be set. A plugin that gets its own code to run
  there can use a redirect or a WebSocket to another server.
- **An old WebView** without "document start scripts" does not run the script at all. There only the requests the WebView
  reports are checked.

A proxy inside the app, as on the PC, would close most of this. It is left out on purpose until it was tried on real phones:

- Android's `ProxyController` knows no single window. The setting counts for every WebView of the app, so also for the prices from
  Yahoo and the analysis in the background, which may run while the broker's window is open. The proxy sees only the name of a
  server, not which window asks. It would have to let the servers of the app pass too, and a plugin could then reach those.
- If the proxy stops while the setting is still there, the app gets no prices until its process ends.
- It may not even close the DNS gap: on the PC that takes a switch of the browser which a WebView does not offer.

The way there: a proxy on `127.0.0.1` that follows the rules of `PageHosts`, set before the first page loads and removed when the
window closes, on an error and at every start of the app. Then check on real phones with an old and a new WebView: prices and
the background analysis with the window open, closed and killed, a change of network, whether profiles follow the proxy, and
which names are still looked up. Running the window in a process of its own would keep the proxy away from the rest of the app.
That is the cleaner way, but the window and the app's JavaScript then need a connection between the two processes.

**What stays after a fetch:** nothing of the broker's page. On the PC its cookies, storage and cache only live in memory. On the
phone the window has a WebView profile of its own, which is emptied when the window closes and deleted at the next start of the
app. A WebView without profiles shares its storage with the app: there the app removes all cookies, the cache and the storage of
the visited servers. So every `fw.page.open` starts logged out, also a second one in the same fetch.

**The limit of this protection:** a plugin works inside the broker's page after you log in. The app has no step for orders, but
it cannot rule out that a malicious plugin does something on that page or sends data through the servers it names. That is why every version is
fixed by its checksum, and why the shop shows whether somebody looked at it:

- **Verified**: the maintainer read exactly this version. This is not a guarantee.
- **Not verified**: the list does not say that the maintainer read this version. Install it only if you trust the author.

### Review and release

Every new version of a plugin, also a small fix, goes the same way before it enters the plugin repository:

1. The automatic checks of the plugin repository run.
2. The maintainer reads the version and approves it. Nobody else does.
3. Only the maintainer sets `verified`, and it counts for that one version. The next version does not inherit it.

## Open automation and the broker's terms

A plugin does not disguise itself. On the PC the browser keeps its own user agent (`HeadlessChrome` while it is hidden) and
tells the page that it is automated (`navigator.webdriver`). On the phone the window is Android's WebView with the identity
Android gives it; the app changes nothing about it, but a WebView carries no automation flag.

A plugin has to keep to the broker's terms of use. Read them before you write, publish or install one: if they forbid automated
access, do not use a plugin for that broker. A broker may refuse or block an automated browser. That is not to be worked
around: a plugin or a change that hides the automation is not accepted.

## Writing one

```js
definePlugin({
  async fetch(fw) {
    await fw.page.open('https://broker.example/login', { title: { en: 'Please log in', de: 'Bitte anmelden' } });
    // … wait until the depot is there, then
    return {
      positions: [{ isin: 'XX0000000001', wkn: '', name: 'Example', shares: 2, price: 12.5, buy_price: 10 }],
      transactions: [{ isin: 'XX0000000001', name: 'Example', type: 'BUY', shares: 2, price: 10, total_amount: 21, fees: 1, taxes: 0,
        date: '02.03.2026', order_no: '4711' }],
    };
  },
});
```

`isin` may be missing in a position; the app then finds it by the name in the bookings. `type` is `BUY`, `SELL` or `DIVIDEND`.
One invalid value refuses the whole result, and an empty list never clears the depot.

To try it, copy the plugin repository, add your plugin, and start the app with
`DEPOTLIVE_PLUGIN_SOURCE=/path/to/the/copy ./start.sh`. The shop then shows the local files.
How to submit it is described in the README of the plugin repository. **Plugins from others are not accepted yet**: the
[rights to contributions](../CONTRIBUTING.md#rights-to-contributions) are a draft that is not in force.
