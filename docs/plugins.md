# Plugins

FolioWarden contains no broker itself. A plugin reads one broker, and everyone installs the ones they need in the app under
**Sync → Connect a bank or broker**, on the PC and on the phone.

## How it works

1. The app reads `index.json` of the plugin repository. Its address is `repository` in
   [`frontend/src/plugins/source.json`](../frontend/src/plugins/source.json), as `owner/name` on GitHub. While it is empty, the shop is closed.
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

The app opens only `https` pages of the `hosts` in the manifest.

**The limit of this protection:** a plugin works inside the broker's page after you log in. The app has no step for orders, but
it cannot rule out that a malicious plugin does something on that page or sends data through it. That is why every version is
fixed by its checksum, and why the shop shows whether somebody looked at it:

- **Verified**: a maintainer read exactly this version. This is not a guarantee.
- **Not verified**: nobody did. Install it only if you trust the author.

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
How to submit it is described in the README of the plugin repository.
