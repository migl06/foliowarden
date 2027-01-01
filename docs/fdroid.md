# F-Droid and Obtainium

How the Android app gets into app stores that are not Google's, and shows its updates there. The state of each way:

| Way | For | State |
|---|---|---|
| [Own repository](#own-repository) | F-Droid, Droid-ify, Neo Store | built by `pages.yml`; online as soon as the maintainer has set its key |
| [Obtainium](#obtainium) | Obtainium | reads the releases on GitHub, link on the [project page](https://migl06.github.io/foliowarden/#android); not tried on a phone |
| [Main repository of F-Droid](#main-repository-of-f-droid) | F-Droid, Droid-ify, Neo Store | not submitted, too early |
| [IzzyOnDroid](#izzyondroid) | | its rules exclude this app |

The own repository and Obtainium hand out the same file as the release on GitHub, with the same signature. Changing between
them needs no uninstalling.

## In this repository

- Store listing in `fastlane/metadata/android`: `en-US` has title, short and full text, icon, phone screenshots and
  `changelogs/<versionCode>.txt` (at most 500 characters; every release needs one). `de-DE` has the texts; clients take the rest
  from `en-US`. `tests/test_fdroid.py` checks the limits.
- The screenshots come from `tools/site_images.py`. They show the web interface at phone size with invented data, not a phone.
- No Google services plugin and no Google or Firebase library. Google's dependency list is left out of the APK signature
  (`dependenciesInfo`), and so are the desktop libraries that iroh's Java jar carries.
- The release APK holds the libraries for `arm64-v8a` only. `x86_64` is for the emulator and only in the builds for tests.
- R8 shrinks the release (part of the Android Gradle plugin, free software); names are not obfuscated. The native libraries in
  the APK are compressed, so the download is smaller and Android unpacks them when it installs the app.

## Own repository

Address: `https://migl06.github.io/foliowarden/fdroid/repo`. The workflow `pages.yml` publishes it together with the project page,
started by hand after every release. It needs the key of the repository ([set-up](github-settings.md#f-droid-repository)). Without
the key, only the page is published, and the page says nothing about F-Droid clients. With it, `tools/site_build.py` adds their
part with the fingerprint and the QR code.

`tools/fdroid_repo.py` builds the repository from downloaded releases. It takes the newest three and stops without a result
unless each APK matches `SHA256SUMS`, has a valid signature with exactly the certificate named in every release, and has the
right package name and version, and is no debug build. In the end it looks into the index: only the checked versions may be in it.

To build it by hand:

```bash
python3 -m venv /tmp/fdroid && /tmp/fdroid/bin/pip install -r tools/fdroid-requirements.txt
gh release download v1.2.3 -R migl06/foliowarden --dir releases/v1.2.3   # APK and SHA256SUMS, one folder per release
touch -d "2027-01-31" releases/v1.2.3/*.apk                              # the date that clients show
/tmp/fdroid/bin/python tools/fdroid_repo.py releases out                 # out becomes fdroid/repo on the site
```

It needs Java and `ANDROID_HOME`. It prints the SHA-256 of the repository's certificate and the link with `?fingerprint=` that
people add in their client.

**The key** is a key of its own, not the one that signs the app; the tool refuses the app's key. It only signs the index. Whoever
has it can offer another file, but a phone with the app installed refuses an update with a foreign signature. If it is lost,
everybody has to add the repository again. The tool reads it only from the environment:

| Variable | |
|---|---|
| `FDROID_KEYSTORE_FILE` | path of the PKCS12 file |
| `FDROID_KEYSTORE_PASSWORD`, `FDROID_KEY_PASSWORD` | the same password twice in this format |
| `FDROID_KEY_ALIAS` | the name of the key; its first letters become a public file name in the index |

`fdroid` and the tools for the APK run in a temporary folder. Only the files that clients read are copied to the result.

## Obtainium

Add the address `https://github.com/migl06/foliowarden` as an app, or open `obtainium://add/https://github.com/migl06/foliowarden`
on the phone. Obtainium looks at the published releases; each has exactly one APK. Drafts are invisible to it.

## Main repository of F-Droid

Not submitted. The [inclusion policy](https://f-droid.org/docs/Inclusion_Policy/) and the reviewers have the last word. Follow-up:
[#73](https://github.com/migl06/foliowarden/issues/73).

- **Time:** an app should have been developed in public for at least 6 months. This one is public since 29 December 2026, so not
  before the end of June 2027. Exceptions in the policy: proven users, an author with other apps on F-Droid, an app for one event.
- **Signature:** F-Droid builds the app itself and signs with its own key. Changing between that version and ours means
  uninstalling, which deletes the app's data. The other way is a reproducible build with our signature (`Binaries`,
  `AllowedAPKSigningKeys`); not tried.

### Build steps

1. JDK 21, Android SDK platform 37, Node 24 or newer with npm (the Capacitor CLI asks for it).
2. `npm ci` and `npm ci --prefix frontend`
3. `npm run build --prefix frontend` (web part)
4. `npx cap sync android` (copies it into the Android project)
5. `cd android && ./gradlew assembleRelease` (unsigned without `ANDROID_KEYSTORE_FILE`)

### Draft of the recipe

For `metadata/io.github.migl06.foliowarden.yml` in [fdroiddata](https://gitlab.com/fdroid/fdroiddata). Title, texts and pictures
come from `fastlane/`. It has never been run. Replace `<commit>` with the full hash of the release tag.

```yaml
Categories:
  - Finance Manager
  - Market & Price
License: AGPL-3.0-or-later
AuthorName: migl06
SourceCode: https://github.com/migl06/foliowarden
IssueTracker: https://github.com/migl06/foliowarden/issues
Changelog: https://github.com/migl06/foliowarden/blob/HEAD/CHANGELOG.md

AntiFeatures:
  NonFreeNet:
    en-US: Uses Yahoo Finance, Tradegate, Parqet logos and the TradingView chart.

RepoType: git
Repo: https://github.com/migl06/foliowarden.git

Builds:
  - versionName: 0.1.0
    versionCode: 6
    commit: <commit>
    subdir: android/app
    sudo:
      # open: Debian's Node is probably older than 24, see "Open questions"
      - apt-get update
      - apt-get install -y npm openjdk-21-jdk-headless
      - update-java-alternatives -a
    init:
      - cd ../..
      - npm ci
      - npm ci --prefix frontend
    prebuild:
      - cd ../..
      - npm run build --prefix frontend
      - npx --no-install cap sync android
    scandelete:
      - frontend/node_modules
    gradle:
      - yes

AutoUpdateMode: Version
UpdateCheckMode: Tags ^v\d+\.\d+\.\d+$
UpdateCheckData: android/app/build.gradle|versionCode\s(\d+)|VERSION|(.+)
CurrentVersion: 0.1.0
CurrentVersionCode: 6
```

`UpdateCheckData` is needed because `versionName` is read from the file `VERSION`.

### Answered

- **Ready-built libraries** (iroh, JNA): the policy allows ready-built binaries from trusted Maven repositories such as Maven
  Central if they are free software. `computer.iroh:iroh-android` is MIT or Apache-2.0
  ([source](https://github.com/n0-computer/iroh-ffi)), JNA Apache-2.0 or LGPL.
- **Node and the tools npm brings** (Rolldown, Lightning CSS, Tailwind Oxide): according to the policy, ready-built free binaries
  of current Node versions and of build tools that Debian does not have "can be acceptable".

### Open questions

**Build**

- **Node:** how the recipe gets version 24 onto the build server.
- **The scanner** may object to ready-built files in the root `node_modules`, which must stay because Gradle builds Capacitor
  from there.
- **Android lint once stopped the release build** on one computer (`lintVitalRelease`: "MainActivity must extend
  android.app.Activity", the same for `DepotWidgetSmall`), cause unknown. Later builds passed.

**Policy**

- **Plugins are code loaded at run time.** Only when the user installs one: a JavaScript file from the plugin repository, fixed
  by its SHA-256, run in a sandbox ([plugins.md](plugins.md)). The shop reads the repository named in
  `frontend/src/plugins/source.json`. The policy wants an opt-in that explains that F-Droid's checks are bypassed. Does the shop
  say that clearly enough, and do plugins count towards `NonFreeAdd` or `NonFreeNet`?
- **Anti-features for outside services:** Yahoo Finance, Tradegate, `assets.parqet.com` and TradingView are not free services.
  TradingView also runs its own non-free script in a frame inside the app. A reviewer may want more than `NonFreeNet`, or ask to
  make logos and chart switchable. `Tracking` could be argued, because these services learn which securities are asked for
  without a separate question.
- **Other services:** ECB, Eurostat, GitHub (plugin shop), iroh's public relay and discovery servers, ntfy (only if turned on).
  Whether any of them needs a note is open.
- **Sayings:** the licence of `frontend/src/sprueche.json` ([note](../frontend/src/sprueche.LICENSE.md)) covers the collection
  from Wikiquote (CC BY-SA 4.0), not the quoted works. Is that acceptable?

## IzzyOnDroid

No application. Its [rules](https://izzyondroid.org/docs/general/AppInclusionPolicy/) exclude apps whose code was made fully or
in part by generative AI, and apps that are a front end for large AI services or connect to them. Both apply: parts of this code
were written with AI, and FolioWarden can connect to such services.

## Google's check of developers

What Google's [FAQ](https://developer.android.com/developer-verification/guides/faq) says (read on 31 December 2026):

- Certified Android devices from Android 8 on are to install apps only from developers who have proven their identity and
  registered their apps. Since 30 September 2026 this counts for some stores in some regions. Other stores and files installed
  directly are not affected yet; the global rollout begins in 2027.
- After that, an app that is not registered can only be installed **or updated** with ADB or after the user has gone through the
  "advanced flow" once: developer mode, a restart, a day of waiting and a confirmation.
- A full account costs 25 dollars and needs a proof of identity. An account without one is free and reaches up to 50 devices.

It would affect every way on this page. Whether FolioWarden gets registered is for the maintainer to decide.
