# F-Droid

Preparation for listing the Android app in the main F-Droid repository. **Nothing has been submitted, and the recipe below has
never been run** with `fdroidserver`. Submit only after the first GitHub release, so that the tag `v<version>` exists.

## In this repository

- No Google services plugin and no Google or Firebase library. Google's dependency list is left out of the APK signature
  (`dependenciesInfo`), and so are the desktop libraries that iroh's Java jar carries.
- Store listing in `fastlane/metadata/android/en-US` and `de-DE`: title, short and full text, icon, phone screenshots and
  `changelogs/<versionCode>.txt` (at most 500 characters; every release needs one per language).
- The screenshots come from `tools/site_images.py`. They show the web interface at phone size with invented data, not a phone.

## Build steps

1. JDK 21, Android SDK platform 36, Node 22.13 or newer with npm (`pdfjs-dist` and the Capacitor CLI ask for it).
2. `npm ci` and `npm ci --prefix frontend`
3. `npm run build --prefix frontend` (web part)
4. `npx cap sync android` (copies it into the Android project and writes `capacitor-cordova-android-plugins`)
5. `cd android && ./gradlew assembleRelease` (unsigned without `ANDROID_KEYSTORE_FILE`)

## Draft of the recipe

For `metadata/io.github.migl06.foliowarden.yml` in [fdroiddata](https://gitlab.com/fdroid/fdroiddata). Title, texts and pictures
come from `fastlane/`. Replace `<commit>` with the full hash of the release tag.

```yaml
Categories:
  - Money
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
      # open: Debian's Node may be too old, see "Open questions"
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

## Open questions

None of these is decided. F-Droid's [inclusion policy](https://f-droid.org/docs/Inclusion_Policy/) and reviewers have the last word.

**Build**

- **The release build stops in Android lint here.** `assembleRelease` fails in `lintVitalRelease` ("MainActivity must extend
  android.app.Activity", the same for `DepotWidgetSmall`), with and without the changes above. With the lint tasks left out it
  builds. Cause unknown; it may be this computer only. It has to be solved before the first release, because `release.yml`
  runs the same task.
- **iroh comes ready-built** from Maven Central (`computer.iroh:iroh-android`, MIT or Apache-2.0, with `libiroh_ffi.so`; source:
  [n0-computer/iroh-ffi](https://github.com/n0-computer/iroh-ffi)). JNA (Apache-2.0 or LGPL) does too. Does F-Droid accept that,
  or must iroh be built from Rust in the recipe?
- **Node:** which version the build server has, and how to get a newer one if needed.
- **npm brings ready-built tools** (Rolldown, Lightning CSS, Tailwind Oxide). They only run during the build. The scanner may
  still object, also to files in the root `node_modules`, which must stay because Gradle builds Capacitor from there.
- **Signature:** F-Droid signs with its own key, so changing between the GitHub APK and F-Droid means uninstalling. The other
  way is a reproducible build with our signature (`Binaries`, `AllowedAPKSigningKeys`); not tried.

**Policy**

- **Plugins are code loaded at run time.** Only when the user installs one: a JavaScript file from the plugin repository, fixed
  by its SHA-256, run in a sandbox ([plugins.md](plugins.md)). The shop is closed while `frontend/src/plugins/source.json` names
  no repository. Is that enough consent for F-Droid once it is open, and do plugins count towards `NonFreeAdd` or `NonFreeNet`?
- **Anti-features for outside services:** Yahoo Finance, Tradegate, `assets.parqet.com` and TradingView are not free services.
  TradingView also runs its own non-free script in a frame inside the app. A reviewer may want more than `NonFreeNet`, or ask to
  make logos and chart switchable. `Tracking` could be argued, because these services learn which securities are asked for
  without a separate question.
- **Other services:** ECB, Eurostat, GitHub (plugin shop), iroh's public relay and discovery servers, ntfy (only if turned on).
  Whether any of them needs a note is open.
- **Sayings:** the licence of `frontend/src/sprueche.json` ([note](../frontend/src/sprueche.LICENSE.md)) covers the collection
  from Wikiquote (CC BY-SA 4.0), not the quoted works. Is that acceptable?
