#!/usr/bin/env python3
"""Builds our own F-Droid repository from downloaded releases.

    python3 tools/fdroid_repo.py <releases> <output>

<releases> holds one folder per release, named like its tag (v1.2.3), with foliowarden-1.2.3.apk and SHA256SUMS in it. The newest
three are checked and taken; one that fails stops everything. <output> must be empty or missing and gets what belongs under URL,
nothing else. The date a client shows for a version is the file time of its APK.

Needs Java, ANDROID_HOME with build-tools 34 or newer, and fdroid (tools/fdroid-requirements.txt) in the PATH or next to this Python.
The key of the repository is its own, never the one of the app. It comes only from the environment: FDROID_KEYSTORE_FILE,
FDROID_KEYSTORE_PASSWORD, FDROID_KEY_ALIAS and FDROID_KEY_PASSWORD. Java names a public file in the index after the alias.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, "fastlane", "metadata", "android")
URL = "https://migl06.github.io/foliowarden/fdroid/repo"
SOURCE = "https://github.com/migl06/foliowarden"
PACKAGE = "io.github.migl06.foliowarden"
APP_CERTIFICATE = "06866d11fbed3cf5b976d9b401cc376519dac019ca2c4f13f07e29f759d9cae3"
KEEP = 3
KEY = ("FDROID_KEYSTORE_FILE", "FDROID_KEYSTORE_PASSWORD", "FDROID_KEY_ALIAS", "FDROID_KEY_PASSWORD")
SECRET = ("FDROID_KEYSTORE_PASSWORD", "FDROID_KEY_PASSWORD")
# what clients read; fdroid also leaves status files with the command line and the system in the same folder
PUBLIC = {"entry.jar", "entry.json", "index-v2.json", "index-v1.jar", "index-v1.json", "index.jar", "index.xml",
          "index.html", "index.css", "index.png", "icons", PACKAGE}


class Refused(Exception):
    """Why there is no repository."""


def run(command, **kwargs):
    """The tools for the APK never see the key."""
    env = {k: v for k, v in os.environ.items() if k not in KEY}
    return subprocess.run(command, capture_output=True, text=True, errors="replace", env=env, **kwargs)


def build_tools():
    """The newest apksigner and aapt2; apksigner before 34 accepts some broken signatures."""
    folder = os.path.join(os.environ.get("ANDROID_HOME") or "", "build-tools")
    found = []
    for name in os.listdir(folder) if os.path.isdir(folder) else ():
        tools = [os.path.join(folder, name, tool) for tool in ("apksigner", "aapt2")]
        if re.fullmatch(r"\d+(\.\d+)*", name) and all(map(os.path.isfile, tools)):
            found.append(([int(n) for n in name.split(".")], tools))
    if not found or max(found)[0][0] < 34:
        raise Refused("ANDROID_HOME has no build-tools 34 or newer with apksigner and aapt2")
    return max(found)[1]


def find_fdroid():
    beside = os.path.join(os.path.dirname(sys.executable), "fdroid")
    found = beside if os.path.isfile(beside) else shutil.which("fdroid")
    if not found:
        raise Refused("fdroid is missing: pip install -r tools/fdroid-requirements.txt")
    return os.path.abspath(found)


def newest_releases(folder):
    """[(version, folder)], the newest first."""
    if not os.path.isdir(folder):
        raise Refused(f"no folder {folder}")
    found = []
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if not re.fullmatch(r"v(0|[1-9]\d*)(\.(0|[1-9]\d*)){2}", name, re.A) or os.path.islink(path) or not os.path.isdir(path):
            raise Refused(f"{name!r} is not the folder of a release (v1.2.3)")
        found.append((name[1:], path))
    if not found:
        raise Refused(f"no release in {folder}")
    return sorted(found, key=lambda r: [int(n) for n in r[0].split(".")], reverse=True)[:KEEP]


def expected_sum(path, apk):
    sums = {}
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise Refused(f"SHA256SUMS cannot be read ({type(error).__name__})") from error
    for line in lines:
        match = re.fullmatch(r"([0-9a-f]{64}) [ *]([A-Za-z0-9][A-Za-z0-9._-]*)", line)
        if not match or match[2] in sums:
            raise Refused("SHA256SUMS has a line that is not a sum and a plain file name, or a name twice")
        sums[match[2]] = match[1]
    if apk not in sums:
        raise Refused(f"SHA256SUMS does not name {apk}")
    return sums[apk]


def certificates(apksigner, path, *options):
    """SHA-256 of every certificate a valid signature names."""
    result = run([apksigner, "verify", "--print-certs", *options, path])
    if result.returncode:
        raise Refused(f"{os.path.basename(path)} has no valid signature")
    return set(re.findall(r"certificate SHA-256 digest: ([0-9a-f]{64})\b", result.stdout))


def take_apk(version, folder, target, tools):
    """Copies the APK of a release and checks the copy; its versionCode and sum."""
    apksigner, aapt2 = tools
    name = f"foliowarden-{version}.apk"
    source, copy = os.path.join(folder, name), os.path.join(target, name)
    if [n for n in os.listdir(folder) if n.lower().endswith(".apk")] != [name] or os.path.islink(source) or not os.path.isfile(source):
        raise Refused(f"the only APK of the release has to be {name}")
    expected = expected_sum(os.path.join(folder, "SHA256SUMS"), name)
    shutil.copy2(source, copy)
    with open(copy, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != expected:
        raise Refused(f"{name} does not match SHA256SUMS")
    if certificates(apksigner, copy) != {APP_CERTIFICATE}:
        raise Refused(f"{name} is not signed with the certificate of the app")
    badging = run([aapt2, "dump", "badging", copy])
    head = re.search(r"^package: name='([^']*)' versionCode='([1-9]\d*)' versionName='([^']*)'", badging.stdout, re.M)
    if badging.returncode or not head:
        raise Refused(f"aapt2 cannot read {name}")
    if head[1] != PACKAGE:
        raise Refused(f"{name} has another package name")
    if head[3] != version:
        raise Refused(f"{name} has another versionName")
    if re.search(r"^(application-debuggable|testOnly)", badging.stdout, re.M):
        raise Refused(f"{name} is a debug or test build")
    return int(head[2]), digest


def write_json(path, value):
    """fdroid reads YAML, and JSON is YAML."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=2)


def write_inputs(work, builds, apksigner):
    """What `fdroid update` reads. Only names of variables are written, never a password."""
    # the link keeps the path of the key out of the command lines and messages of fdroid
    os.symlink(os.path.abspath(os.environ["FDROID_KEYSTORE_FILE"]), os.path.join(work, "keystore"))
    shutil.copy(os.path.join(STORE, "en-US", "images", "icon.png"), os.path.join(work, "icon.png"))
    write_json(os.path.join(work, "config.yml"), {
        "repo_url": URL,
        "repo_name": "FolioWarden",
        "repo_description": "The Android app FolioWarden, built and signed by its developer. The same files as in the releases on GitHub.",
        "repo_icon": "icon.png",
        "archive_older": 0,
        "sdk_path": os.environ["ANDROID_HOME"],
        "apksigner": apksigner,
        "cachedir": "cache",
        "keystore": "keystore",
        "repo_keyalias": {"env": "FDROID_KEY_ALIAS"},
        "keystorepass": {"env": "FDROID_KEYSTORE_PASSWORD"},
        "keypass": {"env": "FDROID_KEY_PASSWORD"},
    })
    os.chmod(os.path.join(work, "config.yml"), 0o600)
    # names and descriptions as in fdroiddata, for clients without the main repository
    write_json(os.path.join(work, "config", "categories.yml"), {
        "Finance Manager": {"name": "Finance Manager", "description": "Track expenses, budgets, income, and personal financial accounts"},
        "Market & Price": {"name": "Market & Price", "description": "Price, exchange rate, stock"},
    })
    write_json(os.path.join(work, "config", "antiFeatures.yml"), {
        "NonFreeNet": {"name": "Non-Free Network Services",
                       "description": "This app promotes or depends entirely on a non-free network service"},
    })
    write_json(os.path.join(work, "metadata", PACKAGE + ".yml"), {
        "Categories": ["Finance Manager", "Market & Price"],
        "License": "AGPL-3.0-or-later",
        "AuthorName": "migl06",
        "SourceCode": SOURCE,
        "IssueTracker": SOURCE + "/issues",
        "Changelog": SOURCE + "/blob/HEAD/CHANGELOG.md",
        "AntiFeatures": {"NonFreeNet": {"en-US": "Uses Yahoo Finance, Tradegate, Parqet logos and the TradingView chart."}},
        "AllowedAPKSigningKeys": [APP_CERTIFICATE],
        # fdroid shows the changes of a version only if it is listed here
        "Builds": [{"versionName": version, "versionCode": code, "commit": "v" + version} for version, code, _ in reversed(builds)],
        "CurrentVersion": builds[0][0],
        "CurrentVersionCode": builds[0][1],
    })
    # titles, texts, pictures and changelogs/<versionCode>.txt have the layout that fdroid looks for here
    shutil.copytree(STORE, os.path.join(work, "metadata", PACKAGE))


def update(fdroid, work):
    result = subprocess.run([fdroid, "update", "--use-date-from-apk"], cwd=work, capture_output=True, text=True, errors="replace",
                            env={**os.environ, "LC_ALL": "C.UTF-8"})
    if result.returncode:
        text = result.stdout + result.stderr
        for name in KEY:
            text = text.replace(os.environ[name], f"<{name}>")
        raise Refused(f"fdroid update failed:\n{text.strip()}")


def check_index(repo, builds):
    """fdroid only warns when it leaves an APK out, so look at what it wrote."""
    try:
        with open(os.path.join(repo, "index-v2.json"), encoding="utf-8") as f:
            packages = json.load(f)["packages"]
        found = {(v["manifest"]["versionName"], v["manifest"]["versionCode"], v["file"]["sha256"])
                 for v in packages[PACKAGE]["versions"].values()}
        noted = all("NonFreeNet" in v["antiFeatures"] for v in packages[PACKAGE]["versions"].values())
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Refused(f"the index of fdroid cannot be read ({type(error).__name__})") from error
    if set(packages) != {PACKAGE} or found != set(builds) or not noted:
        raise Refused("the index of fdroid does not hold exactly the checked versions")


def build(releases, output):
    """Writes the repository and returns the SHA-256 of its certificate."""
    missing = [name for name in KEY if not os.environ.get(name)]
    if missing:
        raise Refused("not set: " + ", ".join(missing))
    if not os.path.isfile(os.environ["FDROID_KEYSTORE_FILE"]):
        raise Refused("FDROID_KEYSTORE_FILE is not a file")
    output = os.path.abspath(output)
    if os.path.lexists(output) and (os.path.islink(output) or not os.path.isdir(output) or os.listdir(output)):
        raise Refused("the output folder exists and is not empty")
    tools, fdroid = build_tools(), find_fdroid()
    chosen = newest_releases(releases)
    with tempfile.TemporaryDirectory(prefix="fdroid-") as work:
        repo = os.path.join(work, "repo")
        os.mkdir(repo)
        builds = [(version, *take_apk(version, folder, repo, tools)) for version, folder in chosen]
        codes = [code for _, code, _ in builds]
        if codes != sorted(set(codes), reverse=True):
            raise Refused("a newer version has to have a higher versionCode")
        write_inputs(work, builds, tools[0])
        update(fdroid, work)
        check_index(repo, builds)
        certificate = certificates(tools[0], os.path.join(repo, "entry.jar"), "--min-sdk-version", "23", "--max-sdk-version", "24")
        if len(certificate) != 1 or certificate == {APP_CERTIFICATE}:
            raise Refused("the repository needs one key of its own, not the key of the app")
        public = os.path.join(work, "public")
        os.mkdir(public)
        for name in PUBLIC | {f"foliowarden-{version}.apk" for version, _, _ in builds}:
            if os.path.exists(os.path.join(repo, name)):
                os.rename(os.path.join(repo, name), os.path.join(public, name))
        os.makedirs(os.path.dirname(output), exist_ok=True)
        # beside the output first: copying to another disk can fail halfway, the rename cannot
        with tempfile.TemporaryDirectory(prefix=".fdroid-", dir=os.path.dirname(output)) as near:
            ready = shutil.copytree(public, os.path.join(near, "repo"))
            os.rename(ready, output)
    return certificate.pop()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("releases")
    parser.add_argument("output")
    args = parser.parse_args()
    try:
        fingerprint = build(args.releases, args.output).upper()
    except Refused as error:
        sys.exit(f"No repository: {error}")
    print(f"Certificate of the repository (SHA-256): {fingerprint}\nLink: {URL}?fingerprint={fingerprint}")


if __name__ == "__main__":
    main()
