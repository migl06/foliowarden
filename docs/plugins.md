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
| Redirect by a named server to another one | refused | refused |
| WebSocket, also in a worker | refused | refused |
| Service worker | switched off | none can be registered; requests of older ones are checked |
| WebRTC, WebTransport | nothing passes | switched off in the page by a script, **see below** |
| DNS (a name that carries data) | only named hosts are looked up | the same |

All traffic of the browser runs through a small proxy of the app, which opens connections to the named servers only, and only on
port 443. On the phone this is [`BrokerProxy.java`](../android/app/src/main/java/io/github/migl06/foliowarden/BrokerProxy.java):

- Android knows a proxy only for all WebViews of a process. So the broker's window runs in a process of its own, with a WebView
  folder of its own. Prices, background analysis and widget stay in the process of the app and never see the proxy.
- The proxy looks up the names itself and never connects to an address of the phone, the home network or the mobile operator.
- It listens on `127.0.0.1`, where other apps of the phone can reach it. Without a random password, new for every window, it does
  nothing for them. The WebView gets this password when the proxy asks for it.
- It runs in the process of the app and ends with the window. If the process of the window is killed, the app notices and the fetch
  ends.
- The process of the window itself looks up no names. The app sets `ANDROID_DNS_MODE=local` there (`guard` in
  [`BrokerActivity.java`](../android/app/src/main/java/io/github/migl06/foliowarden/BrokerActivity.java)). Android's libc reads this
  for every lookup and then does not ask the system, and the process knows no DNS server of its own. So a name in
  `<link rel="dns-prefetch">`, which a WebView looks up without the proxy, never leaves the phone, also while a VPN is on.
- If the WebView is too old for a folder of its own or for a proxy, the window does not open and the app says so.
- It connects directly. In a network that only lets a proxy of its own through, the broker's page does not load.

A second layer works inside the page: a script ([`page_guard.js`](../android/app/src/main/res/raw/page_guard.js)) gives every
page and frame a Content Security Policy with the hosts of the manifest, and switches off WebRTC and service workers.

This gap stays open on the phone:

- **WebRTC** does not use the proxy, only the script stops it. A WebView without "document start scripts" does not run the
  script, so there WebRTC stays open. Everything else is stopped by the proxy there too.

The stop for DNS rests on how Android's libc works, not on a promise of Android. The source of Android 8 to 16 has it. It would not
count for a WebView that asks a DNS server itself instead of Android; WebView 113 and 124 do not.

Binding the process to the network Android keeps to drop packets (netd's number 51) does not work: from Android 14 on only the
system may use it, and every app is refused.

Why nothing in the page or the WebView stops `dns-prefetch` (Chromium's source of 2027-01-01, and version 124):

- `x-dns-prefetch-control: off`, as a header or as `meta`, does not count for an explicit link. It sets a flag of the document
  (`Document::ParseDNSPrefetchControlHeader`), but `PreloadHelper::DnsPrefetchIfNeeded` only asks a setting of the whole WebView,
  which Android offers to no app. A Content Security Policy is not asked either.
- `page_guard.js` is too late. The lookup starts inside the insertion of the element (`HTMLLinkElement::InsertedInto`), also from
  the HTML parser, and a `MutationObserver` only hears of it afterwards. A `Link` header has no element at all.
- The header `Connection-Allowlist` of new versions also stops lookups, but only the server can send it, not a `meta`. The proxy
  cannot add it, because it passes the encrypted connection on untouched.

Measured before the window stopped looking up names, in the emulator with a VPN that wrote down every query of the app (Android 14 with
WebView 113, Android 15 with WebView 124): in the broker's window only `dns-prefetch` asked for a foreign name. `preconnect`,
`preload`, `prefetch`, pictures, frames, redirects and WebSockets asked for none. In a WebView of the app without proxy and
script all of them did. `looksUpNoNameOfThePage` in `BrokerWindowTest.java` repeats this for `dns-prefetch` from the parser, a
script, a header and frames, with a VPN that allows no way around it, and expects no query and no packet of WebRTC.

Tested in the emulator with invented servers on the phone itself (`BrokerWindowTest.java`): redirects, WebSockets from a worker and
from an SVG document, `preconnect`, and prices with the window open, closed and killed. The servers stay out of reach also with the
script left out, as in an old WebView. Not yet tested: a real phone, a real broker, a really old WebView, and Android 8.

**What stays after a fetch:** nothing of the broker's page. On the PC its cookies, storage and cache only live in memory. On the
phone the app deletes the WebView folder of the window as soon as its process has ended, and again at its own next start and
before a new window. So every `fw.page.open` starts logged out, also a second one in the same fetch. What earlier versions left
in the storage of the app is removed once at the start.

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

### Another currency

`currency` is optional, in each position and each booking, and holds for all amounts of that entry. Without it they are in euro.

```js
positions: [{ isin: 'XX0000000001', name: 'Example', shares: 2, price: 1250, buy_price: 1000, currency: 'GBX' }],
```

It is the ISO code (`USD`, `CHF`, …) of a currency the European Central Bank publishes rates for. `GBX` or `GBp` (pence), `ZAC` or
`ZAc` (South African cents) and `ILA` (Israeli agorot) are hundredths; the app divides them. Give the amounts as the broker shows
them and convert nothing yourself.

The app stores euros and keeps the original amounts beside them: a booking at the rate of its day, a price at the newest one, a
purchase price at the rates of the bookings. Without bookings it takes the rate of the day the app first saw the position, and keeps
it. An unknown currency or a missing rate refuses the whole result with a clear message. It never counts as euro, and the depot stays
as it was.

An app from before this field ignores it and would read the amounts as euros. Such a plugin needs the newer app.

`isin` may be missing in a position; the app then finds it by the name in the bookings. `type` is `BUY`, `SELL` or `DIVIDEND`.
One invalid value refuses the whole result, and an empty list never clears the depot.

To try it, copy the plugin repository, add your plugin, and start the app with
`DEPOTLIVE_PLUGIN_SOURCE=/path/to/the/copy ./start.sh`. The shop then shows the local files.
How to submit it is described in the README of the plugin repository. **Plugins from others are not accepted yet**: the
[rights to contributions](../CONTRIBUTING.md#rights-to-contributions) are a draft that is not in force.
