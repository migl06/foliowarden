# Publishing

For the maintainer. Directory rules were read on 24 December 2026; read them again before submitting.

## 1. Before the repository goes public

- [ ] Check the name in the trademark registers (DPMA, EUIPO). To change it: `python3 tools/rename_app.py NAME`.
- [ ] Look at the pictures in `site/img/` (`python tools/site_images.py` makes them again).
- [ ] Replace the Capacitor logo in the start picture of the Android app (`android/app/src/main/res/drawable*/splash.png`).
      Delete or replace `frontend/public/favicon.svg` and `icons.svg` (from the Vite template, with brand logos).
- [ ] Look at the licences that are unclear: the sayings (CC BY-SA 4.0 beside AGPL), `text-unidecode`, `multitasking`,
      `webpki-roots` and `webpki-root-certs` (their text is missing).
- [ ] Have the [rights to contributions](../CONTRIBUTING.md#rights-to-contributions) checked by a lawyer and approve them.
      Only then remove the "not in force" notes (`CONTRIBUTING.md`, both READMEs, pull request template, `plugins.md`, the
      plugin repository). This can also wait: until then, nothing from others is accepted.

## 2. Publish the repository and try what only runs there

- [ ] Make the repository public, then set [protection, security, Actions and labels](github-settings.md).
- [ ] Start the workflows “install on Ubuntu” and “android emulator” by hand; neither has run yet. Name Ubuntu as tested in the
      READMEs only after a green run.
- [ ] On a real phone, with an Android below 15 too if you can: bars and keyboard, lock, widget, sync with the PC.
- [ ] On the PC: switch on Codex CLI and Gemini CLI once and press “Test”.
- [ ] [Create the signing key, back it up and set the secrets](github-settings.md#releases).

## 3. Plugin shop, then the release

The app reads `migl06/foliowarden-plugins` ([`source.json`](../frontend/src/plugins/source.json)). In this order:

1. [ ] Make the plugin repository public and set [its settings](github-settings.md#plugin-repository).
2. [ ] Publish a release `<id>-<version>` with the file `<id>.js` for every entry of its `index.json`.
3. [ ] Start `release.yml` for the version in `VERSION` (0.1.0). It leaves a draft.
4. [ ] Try the APK of the draft on a phone: install one plugin, log in and fetch, on the PC and on the phone, for each broker.
      A page that loads parts from a server the plugin does not name no longer gets them on the phone.
5. [ ] Publish the draft. This creates the tag `v0.1.0`.

For a later version change `VERSION`, `server.json` and `CHANGELOG.md`, raise `versionCode` in `android/app/build.gradle` and add
`fastlane/metadata/android/*/changelogs/<versionCode>.txt`.

## 4. Directly after the release: change these texts

The line numbers are those of the release commit.

| File and line | Change |
|---|---|
| `README.md:14` | drop “not released yet” |
| `README.md:78` | remove this note (with the `[!NOTE]` line above) |
| `README.md:83` | drop “From the first release on” |
| `README.md:229` | remove the sentence |
| `README.md:239` | remove from the planned list |
| `README.de.md:14` | drop “noch ohne Veröffentlichung” |
| `README.de.md:79` | remove this note (with the `[!NOTE]` line above) |
| `README.de.md:84` | drop “Ab dem ersten Release” |
| `README.de.md:234` | remove the sentence (ends on the next line) |
| `README.de.md:245` | remove from the planned list |
| `site/index.html:40` | drop “not released yet”; link the releases page |
| `site/de/index.html:40` | the same in German |
| `SECURITY.md:10` | say which versions get fixes |
| `docs/phone-sync.md:5` | name the release APK first |
| `docs/usage.md:188` | name the release APK first |
| `docs/fdroid.md:4` | the release exists; keep “nothing submitted” until it is |

## 5. Then

- [ ] [Repository description, topics and project page](github-settings.md#description-homepage-and-topics). Start the page
      after the texts above are changed.
- [ ] Google Search Console: add `https://migl06.github.io/foliowarden/` as a URL-prefix property and submit
      `sitemap.xml`. Crawlers only read `robots.txt` at the root of a host, so on `migl06.github.io/foliowarden/` it has no
      effect; the file matters if the page gets its own domain.
- [ ] Bing Webmaster Tools: the same (some AI searches use Bing's index).

## Directories

| Where | Rules, as far as checked | When |
|---|---|---|
| [Official MCP registry](https://registry.modelcontextprotocol.io) | `server.json` is prepared. A server without a published package needs an HTTPS `websiteUrl` ([requirements](https://github.com/modelcontextprotocol/registry/blob/main/docs/reference/server-json/official-registry-requirements.md)). The namespace `io.github.migl06/*` needs a GitHub login with `mcp-publisher`. Set `version` to the release first. | after the first release |
| [awesome-mcp-servers](https://github.com/punkpeye/awesome-mcp-servers/blob/main/CONTRIBUTING.md) | Public repository, one line in alphabetical order, and a link back to the server's listing on Glama (so list it there first). | after the first release |
| [awesome-selfhosted](https://github.com/awesome-selfhosted/awesome-selfhosted-data/blob/master/CONTRIBUTING.md) | Free license, tagged release, **first released more than 4 months ago**, actively maintained, working install instructions. Apps that need a separate server program are excluded, so check that the web app qualifies. **Entries written by an AI are not allowed and lead to a ban: write and submit this one yourself**, including the check box. | 4 months after the first release |
| AlternativeTo, as an alternative to Portfolio Performance, Ghostfolio and Wealthfolio | not checked | any time |
| A post where the users are (for example r/selfhosted, German finance forums) | rules of each place not checked; many restrict promoting your own project | when you can answer questions |

## Keep it honest

No bought links, no invented numbers, ratings or quotes. What helps most is that people use the project and link to it.
