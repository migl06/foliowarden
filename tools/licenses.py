#!/usr/bin/env python3
"""Writes frontend/src/licenses.json: name, version, license and notices of everything the app is built from.

    python3 tools/licenses.py

Reads the installed packages: `npm ci` (root and frontend), the .venv, and Gradle's cache of an Android build. It works
without a network. Run it after every change of a dependency and commit the result; tests/test_licenses.py and
android/app/src/test (LicensesTest) fail when something is missing.
"""
import glob
import hashlib
import importlib.metadata
import json
import os
import re
import subprocess
import sys
import tomllib
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXTS = os.path.join(ROOT, "tools", "license_texts")
OUTPUT = os.path.join(ROOT, "frontend", "src", "licenses.json")
sys.path.append(os.path.join(ROOT, "backend"))  # privacy_check needs it
sys.path.append(os.path.join(ROOT, "tools"))
import privacy_check  # noqa: E402

BUILD_ONLY = {"@capacitor/cli", "@tailwindcss/vite"}  # listed as dependencies, but nothing of them is handed out
ADDS_CODE = ("vite", "rolldown")                       # build tools that put small helpers of theirs into the build

# only where the package itself does not say it in a usable way
PYTHON_LICENSES = {"iroh": "MIT OR Apache-2.0", "jaraco.classes": "MIT", "peewee": "MIT", "sqlcipher3": "Zlib",
                   "text-unidecode": "Artistic License OR GPL-2.0-or-later"}
# never installed on Linux, where this runs: version, license, author and the file in license_texts copied from the wheel
OTHER_SYSTEMS = {"pywin32": ("312", "PSF-2.0", "Mark Hammond (et al)", "pywin32.txt"),
                 "pywin32-ctypes": ("0.2.3", "BSD-3-Clause", "Enthought Inc.", "pywin32-ctypes.txt"),
                 "tzdata": ("2026.6", "Apache-2.0", "Python Software Foundation", "tzdata.txt")}
MAVEN_DEFAULTS = {"androidx.": ("Apache-2.0", "The Android Open Source Project"),
                  "com.google.guava": ("Apache-2.0", "The Guava Authors"),
                  "org.jetbrains": ("Apache-2.0", "JetBrains s.r.o. and contributors"),
                  "org.jspecify": ("Apache-2.0", "The JSpecify Authors")}
LICENSE_FILE = re.compile(r"(licen[cs]e|copying|notice|authors)", re.I)


class Missing(Exception):
    pass


def read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def load(*path):
    return json.loads(read(os.path.join(ROOT, *path)))


# ---------- npm ----------
def _resolve(packages, at, name):
    """Where npm put the package `name` that the one at `at` asks for."""
    while True:
        key = f"{at}/node_modules/{name}" if at else f"node_modules/{name}"
        if key in packages:
            return key
        if not at:
            return None
        at = at.rsplit("/node_modules/", 1)[0] if "/node_modules/" in at else ""


def npm_walk(packages, names):
    """Lockfile keys of `names` and all they need at run time. Optional dependencies are binaries of single systems."""
    seen, todo = set(), [("", name) for name in names]
    while todo:
        at, name = todo.pop()
        if name in BUILD_ONLY:
            continue
        key = _resolve(packages, at, name)
        if key is None:
            raise Missing(f"npm package {name} is not in package-lock.json")
        if key in seen:
            continue
        seen.add(key)
        entry = packages[key]
        optional = {n for n, m in entry.get("peerDependenciesMeta", {}).items() if m.get("optional")}
        todo += [(key, n) for n in {**entry.get("dependencies", {}), **entry.get("peerDependencies", {})} if n not in optional]
    return seen


def npm_runtime():
    """{(name, version): folder of the installed package}"""
    out = {}
    for base in ("", "frontend"):
        packages = load(base, "package-lock.json")["packages"]
        keys = npm_walk(packages, load(base, "package.json").get("dependencies", {}))
        if base:
            keys |= {f"node_modules/{n}" for n in ADDS_CODE}
        for key in keys:
            name = key.split("node_modules/")[-1]
            out.setdefault((name, packages[key]["version"]), os.path.join(ROOT, base, key))
    return out


def npm_parts():
    for (name, version), folder in sorted(npm_runtime().items()):
        if not os.path.isfile(os.path.join(folder, "package.json")):
            raise Missing(f"{name} is not installed: npm ci (root and frontend)")
        meta = json.loads(read(os.path.join(folder, "package.json")))
        if meta["version"] != version:
            raise Missing(f"{name} {meta['version']} is installed, the lockfile says {version}: npm ci")
        texts = [read(os.path.join(folder, f)) for f in sorted(os.listdir(folder))
                 if re.match(r"(licen[cs]e|copying|notice)", f, re.I) and os.path.isfile(os.path.join(folder, f))]
        if name == "vite":  # the rest of its file is about packages that only run while building
            texts = [t.split("# Licenses of bundled dependencies")[0] for t in texts]
        author = meta.get("author")
        yield part("web", name, version, meta.get("license"), texts, author.get("name") if isinstance(author, dict) else author)


# ---------- Python ----------
def own_package(folder):
    """(name, version) of a package that lies in this repository."""
    try:
        project = tomllib.loads(read(os.path.join(ROOT, folder, "pyproject.toml")))["project"]
        return project["name"], project["version"]
    except (OSError, KeyError, tomllib.TOMLDecodeError) as e:
        raise Missing(f"requirements.txt: {folder} has no pyproject.toml with name and version") from e


def requirements():
    """{name: version} of requirements.txt, the lines of single systems and the packages of this repository included."""
    out = {}
    for line in read(os.path.join(ROOT, "requirements.txt")).splitlines():
        line = line.split("#")[0].split(";")[0].strip()
        if not line:
            continue
        if line.startswith("./"):
            name, version = own_package(line)
            out[name] = version
            continue
        name, sep, version = line.partition("==")
        if not sep:
            raise Missing(f"requirements.txt: {line} has no fixed version")
        out[name.strip()] = version.strip()
    return out


def site_packages():
    found = glob.glob(os.path.join(ROOT, ".venv", "lib", "python*", "site-packages"))
    if not found:
        raise Missing("no .venv: install the app first")
    return found[0]


def _normal(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def installed():
    return {_normal(d.metadata["Name"]): d for d in importlib.metadata.distributions(path=[site_packages()])}


def python_license(name, meta):
    if name in PYTHON_LICENSES:
        return PYTHON_LICENSES[name]
    short = meta.get("License-Expression") or meta.get("License") or ""
    if short and "\n" not in short and len(short) < 60:
        return short
    return " OR ".join(c.split(" :: ")[-1] for c in meta.get_all("Classifier") or [] if c.startswith("License ::"))


def python_parts():
    have = installed()
    for name, version in requirements().items():
        if name in OTHER_SYSTEMS:
            known, license, author, file = OTHER_SYSTEMS[name]
            if known != version:
                raise Missing(f"{name} {version}: compare OTHER_SYSTEMS and license_texts/{file} with the new wheel")
            yield part("python", name, version, license, [read(os.path.join(TEXTS, file))], author)
            continue
        dist = have.get(_normal(name))
        if dist is None or dist.version != version:
            raise Missing(f"{name} {version} is not installed in .venv: pip install -r requirements.txt")
        files = []
        for f in dist.files or []:
            path = str(f)
            inside = ".dist-info/" in path and ("/licenses/" in path or LICENSE_FILE.match(f.name))
            driver = name == "playwright" and re.fullmatch(r"playwright/driver/(package/)?(LICENSE|NOTICE|ThirdPartyNotices\.txt)", path)
            if (inside or driver) and not path.endswith((".py", ".pyc")):
                files.append(str(f.locate()))
        meta = dist.metadata
        license = python_license(name, meta)
        if license == "AGPL-3.0-or-later" and not files:      # third_party/, under the license of the app
            files = [os.path.join(ROOT, "LICENSE")]
        yield part("python", name, version, license, [read(f) for f in sorted(files)],
                   meta.get("Author") or meta.get("Author-email"))


def iroh_parts():
    """The Rust libraries compiled into iroh, from the list its Python package brings along."""
    sboms = glob.glob(os.path.join(site_packages(), "iroh-*.dist-info", "sboms", "*.json"))
    if not sboms:
        raise Missing("iroh brings no list of its Rust libraries any more")
    for c in sorted(json.loads(read(sboms[0]))["components"], key=lambda c: (c["name"], c["version"])):
        license = " AND ".join(x.get("expression") or x.get("license", {}).get("id", "") for x in c.get("licenses", []))
        yield part("rust", c["name"], c["version"], license, [], c.get("author"))


# ---------- Android ----------
def gradle_modules():
    """["group:name:version"] of the release APK, as Gradle resolves it."""
    res = subprocess.run(["./gradlew", "--offline", "-q", ":app:listRuntimeDependencies"],
                         cwd=os.path.join(ROOT, "android"), capture_output=True, text=True, timeout=900)
    found = [line[4:] for line in res.stdout.splitlines() if line.startswith("DEP ")]
    if res.returncode or not found:
        raise Missing(f"Gradle could not list the dependencies (build the app once):\n{res.stderr[-2000:]}")
    return found


def android_parts(modules):
    cache = os.path.join(os.environ.get("GRADLE_USER_HOME") or os.path.expanduser("~/.gradle"), "caches", "modules-2", "files-2.1")
    for module in modules:
        group, name, version = module.split(":")
        folder = os.path.join(cache, group, name, version)
        license, notice = next((v for k, v in MAVEN_DEFAULTS.items() if group.startswith(k)), ("", ""))
        for pom in glob.glob(os.path.join(folder, "*", "*.pom")):
            text = read(pom)
            names = [n.strip() for n in re.findall(r"<license>\s*<name>(.*?)</name>", text, re.S)]
            if names:
                license = " OR ".join("Apache-2.0" if "Apache" in n else n for n in names)
            people = re.findall(r"<developer>.*?<name>(.*?)</name>.*?</developer>", text, re.S)
            notice = ", ".join(p.strip() for p in people) or notice
        texts = []
        for archive in sorted(glob.glob(os.path.join(folder, "*", "*.[ja]ar"))):
            if archive.endswith("-sources.jar"):
                continue
            with zipfile.ZipFile(archive) as z:
                texts += [z.read(n).decode("utf-8", "replace") for n in sorted(z.namelist())
                          if re.match(r"META-INF/(.*/)?(LICENSE|NOTICE|AL2\.0|LGPL2\.1)(\.txt)?$", n)]
        yield part("android", f"{group}:{name}", version, license, texts, notice)


# ---------- put together ----------
def standard_texts(license):
    """The texts of the licenses named in an SPDX expression, for packages that bring none."""
    ids = re.findall(r"[A-Za-z0-9.+-]+", license)
    aliases = {"LGPL-2.1-or-later": "LGPL-2.1-or-later", "Apache": "Apache-2.0"}
    paths = [os.path.join(TEXTS, aliases.get(i, i) + ".txt") for i in ids]
    return [read(p) for p in dict.fromkeys(paths) if os.path.isfile(p)]


def part(group, name, version, license, texts, notice=None):
    if not license:
        raise Missing(f"{group} {name} {version}: no license found, add it to tools/licenses.py")
    entry = {"group": group, "name": name, "version": version, "license": license}
    if notice:
        # the names are the notice; an address that stands behind one adds nothing to it
        names = re.sub(r"[<(]?\s*[\w.+-]+@[\w-]+(\.[\w-]+)+\s*[>)]?", "", str(notice))
        names = " ".join(names.split()).replace(" ,", ",").strip(" ,")
        if names:
            entry["notice"] = names
    entry["texts"] = texts or standard_texts(license)
    return entry


def own_parts():
    yield part("own", "{app}", read(os.path.join(ROOT, "VERSION")).strip(), "AGPL-3.0-or-later",
               [read(os.path.join(ROOT, "LICENSE"))])
    sayings = read(os.path.join(ROOT, "frontend", "src", "sprueche.LICENSE.md"))
    yield part("content", "Sayings (Wikiquote)", "", "CC-BY-SA-4.0", [sayings, read(os.path.join(TEXTS, "CC-BY-SA-4.0.txt"))])


def text_key(text):
    """License texts name their authors' addresses. They are published notices, not private data: their line says so to
    tools/privacy_check.py. Anything else it would find stops the run."""
    found = set(privacy_check.general_kinds(json.dumps(text, ensure_ascii=False)))
    if found - {"E-Mail-Adresse"}:
        raise Missing(f"a license text looks private ({', '.join(sorted(found))}): {text[:200]}")
    return hashlib.sha256(text.encode()).hexdigest()[:12] + ("-privacy-ok" if found else "")


def render(parts):
    """One line per part, so that a change shows in a diff and LicensesTest.java can search it. Equal texts are stored once."""
    texts, lines = {}, []
    for p in parts:
        keys = []
        for text in p["texts"]:
            text = text.replace("\r\n", "\n").strip("\n")
            key = text_key(text)
            texts[key] = text
            keys.append(key)
        lines.append(json.dumps({**p, "texts": list(dict.fromkeys(keys))}, ensure_ascii=False, separators=(",", ":")))
    body = ",\n".join(f"{json.dumps(k)}:{json.dumps(v, ensure_ascii=False)}" for k, v in sorted(texts.items()))
    return '{"parts":[\n' + ",\n".join(lines) + '\n],"texts":{\n' + body + "\n}}\n"


def main():
    try:
        out = render([*own_parts(), *npm_parts(), *android_parts(gradle_modules()), *python_parts(), *iroh_parts()])
    except Missing as e:
        sys.exit(str(e))
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(out)
    print(f"{OUTPUT}: {len(json.loads(out)['parts'])} parts, {len(out) // 1024} KB")


if __name__ == "__main__":
    main()
