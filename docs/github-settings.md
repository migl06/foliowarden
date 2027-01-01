# Settings of the public repositories

What has to be set on GitHub once. The files in the repository do not do this by themselves. Run the commands as the owner,
after the first push of `main`, with `gh` logged in. Then set:

```bash
REPO=migl06/foliowarden
```

The plugin repository has its [own section](#plugin-repository).

## Description, homepage and topics

What GitHub search and search engines show for the repository. At most 20 topics, lower case with hyphens.

```bash
gh repo edit $REPO \
  --description "Open-source (AGPL) local portfolio tracker for stocks and ETFs with limits for AI agents: MCP read access and paper trading. Linux and Android." \
  --homepage "https://migl06.github.io/foliowarden/" \
  --add-topic portfolio-tracker,portfolio-management,stocks,etf,investment-tracker,dividends,personal-finance \
  --add-topic self-hosted,local-first,privacy,mcp,mcp-server,model-context-protocol,ai-agents,paper-trading \
  --add-topic linux,android,fastapi,react,open-source
```

## Project page

The page in `site/` goes online only when you start the workflow. Before the first start, let GitHub Pages take it from Actions:

```bash
gh api -X POST repos/$REPO/pages -f build_type=workflow
gh workflow run pages.yml -R $REPO
```

With the key from [F-Droid repository](#f-droid-repository), the same workflow also publishes the app for F-Droid clients. Without
it, only the page goes online and the run shows a warning.

The preview picture of links to the repository itself is set by hand: Settings → General → Social preview, upload
`site/img/preview.png`.

## Labels

```bash
gh label create "difficulty: 1" -R $REPO --force -c c2e0c6 -d "Mechanical, any agent"
gh label create "difficulty: 2" -R $REPO --force -c bfdadc -d "Small and clearly specified, any agent"
gh label create "difficulty: 3" -R $REPO --force -c fef2c0 -d "Medium, mid-tier model or stronger"
gh label create "difficulty: 4" -R $REPO --force -c f9d0c4 -d "Hard: money, encryption, permissions, user data"
gh label create "difficulty: 5" -R $REPO --force -c e99695 -d "Open question, direction confirmed by the maintainer first"
gh label create "needs-human" -R $REPO --force -c d93f0b -d "The rest needs a person"
gh label create "bug" -R $REPO --force -c d73a4a -d "Something does not work"
gh label create "enhancement" -R $REPO --force -c a2eeef -d "Feature or task"
gh label create "documentation" -R $REPO --force -c 0075ca -d "Only docs, texts or pictures"
gh label create "maintenance" -R $REPO --force -c c5def5 -d "CI, build, tooling, refactoring, releases"
gh label create "dependencies" -R $REPO --force -c 0366d6 -d "Updates of packages and actions"
gh label create "question" -R $REPO --force -c d876e3 -d "Decision or research before code"
gh label create "broker" -R $REPO --force -c 5319e7 -d "Support for a broker or bank"
gh label create "accessibility" -R $REPO --force -c 0e8a16 -d "Accessibility barrier"
```

## Merging and discussions

Only squash merges, with the pull request title as commit message and an empty body, so no trailer slips in.

```bash
gh repo edit $REPO --enable-squash-merge --enable-merge-commit=false --enable-rebase-merge=false \
  --enable-auto-merge --delete-branch-on-merge --allow-update-branch --enable-discussions
gh api -X PATCH repos/$REPO -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=BLANK
```

## Protection of `main`

Every change goes through a pull request with a green `all checks passed`, for administrators too. The number of required
approvals is 0: **the maintainer needs no approval** (nobody can approve their own pull request). **Others do need the
maintainer:** a fork has no write access, so only the maintainer can merge it, and `CODEOWNERS` asks for the review.

The check must have run once before GitHub knows its name.

```bash
gh api -X PUT repos/$REPO/branches/main/protection --input - <<'JSON'
{
  "required_status_checks": {"strict": true, "checks": [{"context": "all checks passed"}]},
  "enforce_admins": true,
  "required_pull_request_reviews": {"required_approving_review_count": 0},
  "required_conversation_resolution": true,
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON
```

If you give a second person write access, they could merge without your approval. Then set
`required_approving_review_count` to 1 and `require_code_owner_reviews` to true, and merge your own pull requests by another
way you choose then.

## Security

```bash
gh api -X PUT repos/$REPO/private-vulnerability-reporting
gh api -X PUT repos/$REPO/vulnerability-alerts
gh api -X PATCH repos/$REPO --input - <<'JSON'
{"security_and_analysis": {"secret_scanning": {"status": "enabled"}, "secret_scanning_push_protection": {"status": "enabled"}}}
JSON
```

## Actions

Read-only token, workflows cannot approve pull requests, and the runs of every outside contributor wait for your approval.

```bash
gh api -X PUT repos/$REPO/actions/permissions/workflow -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false
gh api -X PUT repos/$REPO/actions/permissions/fork-pr-contributor-approval -f approval_policy=all_external_contributors
```

## Check

```bash
gh api repos/$REPO/branches/main/protection
gh label list -R $REPO
```

Then open a test pull request and see that all five jobs run and that the merge button stays closed until they are green.

Nothing publishes by itself: `pages.yml` and `release.yml` run only when started by hand, and `release.yml` leaves a draft.

## Releases

`release.yml` builds the signed APK and leaves a **draft** release with `SHA256SUMS`. You publish it. Set up once:

### 1. Create the signing key

On your own computer, **outside every repository**. `keytool` comes with Java and asks for the password itself; use a long,
new one. In this format the key has the same password as the file.

```bash
keytool -genkeypair -storetype PKCS12 -keystore foliowarden-release.p12 -alias foliowarden \
  -keyalg RSA -keysize 4096 -validity 10000 -dname "CN=FolioWarden"
```

### 2. Back it up

Android installs an update only if it is signed with the same key. **If the key or its password is lost, nobody can update:**
every user has to uninstall, which deletes the app's data, and install again. Whoever gets both can sign an update that phones
accept.

- Keep two offline copies of `foliowarden-release.p12` in different places (for example two encrypted USB sticks).
- Keep the password in your password manager, not next to the copies.
- Never put either into a repository, a chat, an issue or a folder that an AI reads.

### 3. Set the secrets

They belong to an environment `release` that only `main` may use and that waits for your approval. Workflows of pull requests
cannot read them. Do not add them as repository secrets.

```bash
gh api -X PUT repos/$REPO/environments/release --input - <<JSON
{
  "reviewers": [{"type": "User", "id": $(gh api user -q .id)}],
  "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}
}
JSON
gh api -X POST repos/$REPO/environments/release/deployment-branch-policies -f name=main

base64 -w0 foliowarden-release.p12 | gh secret set ANDROID_KEYSTORE_BASE64 --env release -R $REPO
gh secret set ANDROID_KEY_ALIAS --env release -R $REPO --body foliowarden
gh secret set ANDROID_KEYSTORE_PASSWORD --env release -R $REPO   # asks, nothing lands in the shell history
gh secret set ANDROID_KEY_PASSWORD --env release -R $REPO        # the same password again
```

### 4. Make a release

1. Done for 0.1.0. For a later version, in a pull request: set `VERSION` and `server.json`, raise `versionCode` in `android/app/build.gradle`, and move everything
   under "Unreleased" in `CHANGELOG.md` into a section for the version. Add
   `fastlane/metadata/android/en-US/changelogs/<versionCode>.txt` for the store listing ([fdroid.md](fdroid.md)).
2. After the merge, start the workflow and approve the job "signed APK":
   `gh workflow run release.yml -R $REPO -f version=1.2.3`
3. Open the draft under Releases, download the APK, check it (`sha256sum -c SHA256SUMS`), try it on a phone, then publish.
   Publishing creates the tag `v1.2.3`.
4. After publishing, run `gh workflow run pages.yml -R $REPO`. Until then F-Droid, Droid-ify and Neo Store do not show the
   update. Obtainium finds it by itself.

A phone with an app that you built yourself has another signature. Android does not install the release over it: save a backup
in the app, uninstall, install, and pair again ([phone sync](phone-sync.md)).

To build a signed APK on your own computer, set `ANDROID_KEYSTORE_FILE` (full path), `ANDROID_KEYSTORE_PASSWORD`,
`ANDROID_KEY_ALIAS` and `ANDROID_KEY_PASSWORD` and run `./gradlew assembleRelease`. Without them the result is unsigned.

## F-Droid repository

`pages.yml` builds our own [F-Droid repository](fdroid.md#own-repository) from the last three published releases and puts it
online together with the project page. Set up once:

### 1. Create its key

A new key, **not the one that signs the app**. Again on your own computer and outside every repository, with a long, new password:

```bash
keytool -genkeypair -storetype PKCS12 -keystore foliowarden-fdroid.p12 -alias repokey \
  -keyalg RSA -keysize 4096 -validity 10000 -dname "CN=FolioWarden F-Droid repository"
keytool -list -v -keystore foliowarden-fdroid.p12 -alias repokey | grep SHA256:   # the fingerprint, for step 4
```

Keep the name `repokey`: it becomes a public file name in the repository, and GitHub blacks out the value of a secret in every log.

### 2. Back it up

Keep two offline copies of `foliowarden-fdroid.p12` in different places and the password in your password manager, as for the
[key of the app](#2-back-it-up). **If this key is lost, every user has to remove the repository and add the new one.** The
installed app and its data stay. Whoever gets the key and its password can sign a false list of versions, but phones refuse a
foreign APK as an update.

### 3. Set the secrets

They belong to an environment `fdroid` that only `main` may use. Create it before you start the workflow; otherwise GitHub creates
one without this limit.

```bash
gh api -X PUT repos/$REPO/environments/fdroid --input - <<'JSON'
{"deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}
JSON
gh api -X POST repos/$REPO/environments/fdroid/deployment-branch-policies -f name=main

base64 -w0 foliowarden-fdroid.p12 | gh secret set FDROID_KEYSTORE_BASE64 --env fdroid -R $REPO
gh secret set FDROID_KEY_ALIAS --env fdroid -R $REPO --body repokey
gh secret set FDROID_KEYSTORE_PASSWORD --env fdroid -R $REPO   # asks, nothing lands in the shell history
gh secret set FDROID_KEY_PASSWORD --env fdroid -R $REPO        # the same password again
gh secret list --env fdroid -R $REPO                           # four names
```

### 4. Publish and compare the fingerprint

Read the pull request that changes `pages.yml` and merge it, if it is still open: `gh pr merge <number> --squash -R $REPO`. Then:

```bash
gh workflow run pages.yml -R $REPO
gh run list --workflow pages.yml -R $REPO --limit 1      # the number of the run
gh run watch <number> -R $REPO
curl -fsS https://migl06.github.io/foliowarden/ | grep -o 'fingerprint=[0-9A-F]*' | sort -u
```

The fingerprint must be the one from step 1, only without the colons. It is also in the summary of the run. The workflow puts it
into the link and the QR code on the page, so nothing has to be typed in. If a secret is wrong or an APK fails its check, the run
stops and the site stays as it was.

**Do not delete the secrets later:** without all four, the next run publishes the page without the repository, and the clients
of your users no longer find it.

### 5. Try it on a phone

1. Open <https://migl06.github.io/foliowarden/#android> on a phone with F-Droid, tap the link and confirm the new repository.
2. Search for FolioWarden: version, icon, pictures and text are there.
3. On a phone that has the APK from GitHub, F-Droid must show the app as installed. It must never ask you to uninstall it.
4. The same in Droid-ify or Neo Store, scan the QR code with F-Droid, and tap the Obtainium link.

## Plugin repository

`migl06/foliowarden-plugins` holds the plugins the app installs, so a merge there reaches users. Every new version passes
the automatic checks, then the maintainer reads and approves it, and only the maintainer sets `verified`
([review](plugins.md#review-and-release)). GitHub settings alone do not enforce the last part: look at `status` in every
change of `index.json`.

In that repository, as files:

- `.github/CODEOWNERS` with `* @migl06`.
- A workflow that runs the checks on every pull request. It uses `pull_request`, not `pull_request_target`, and needs no
  secrets. A job that publishes releases asks for `contents: write` itself and does not run for pull requests.
- A pull request template with the box from [this one](../.github/pull_request_template.md) under "Rights to your
  contribution", and a `CONTRIBUTING.md` that links to the [rights to contributions](../CONTRIBUTING.md#rights-to-contributions)
  and says that they are not in force yet.
- A `LICENSE`.

Then set the same protection as above. `CHECK` is the name of the job that sums up the checks there; it must have run once.

```bash
REPO=migl06/foliowarden-plugins
CHECK="all checks passed"
gh repo edit $REPO --enable-squash-merge --enable-merge-commit=false --enable-rebase-merge=false \
  --enable-auto-merge=false --delete-branch-on-merge --allow-update-branch
gh api -X PATCH repos/$REPO -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=BLANK
gh api -X PUT repos/$REPO/branches/main/protection --input - <<JSON
{
  "required_status_checks": {"strict": true, "checks": [{"context": "$CHECK"}]},
  "enforce_admins": true,
  "required_pull_request_reviews": {"required_approving_review_count": 0},
  "required_conversation_resolution": true,
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON
```

Auto-merge stays off, so nothing is merged before you have read it. Then run the commands under [Security](#security) and
[Actions](#actions) with this `REPO`. As above, a second person with write access would need
`required_approving_review_count` 1 and `require_code_owner_reviews` true.
