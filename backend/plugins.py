"""The plugin shop: what can be installed, and what is installed (port: frontend/src/local/plugins.js).

A plugin is one JavaScript file. It runs in the interface, shut off from everything (frontend/src/plugins/sandbox.js), and can
only ask for the steps plugin_run.py offers. The catalogue is index.json of the repository in frontend/src/plugins/source.json,
the files are attached to its releases. A file is kept only if its SHA-256 is the one in the catalogue, and is checked again
before every run.

An entry may name a logo, icons/<id>.png with its SHA-256. It is handed on (and installed) as a data URL; one that is missing
or does not fit is left out, and the interface shows the monogram.

DEPOTLIVE_PLUGIN_SOURCE names a local copy of that repository instead, to try a plugin that is not published yet."""
import base64
import hashlib
import json
import os
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests
import urllib3

import paths
import system
from i18n import t

_SOURCE = os.path.join(paths.ROOT, "frontend", "src", "plugins", "source.json")
API = 1                      # what plugin_run.py offers; a plugin asking for more is not offered
MAX_BYTES = 1_000_000
ICON_BYTES = 100_000
PNG = b"\x89PNG\r\n\x1a\n"
ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
HOST = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
CACHE_S = 600
_cache = {"at": 0.0, "source": None, "data": None}
_lock = threading.Lock()
_icons = {}                  # SHA-256 -> data URL, checked logos only


class PluginError(Exception):
    """The message is meant for the user."""


def local_source():
    return os.environ.get("DEPOTLIVE_PLUGIN_SOURCE") or None


def repository():
    with open(_SOURCE, encoding="utf-8") as f:
        return json.load(f)["repository"]


def _get(url, limit=MAX_BYTES * 5):
    r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"}, stream=True)
    r.raise_for_status()
    try:
        body = r.raw.read(limit + 1, decode_content=True)
    except urllib3.exceptions.HTTPError as e:      # broken off while reading: not one of requests' errors
        raise requests.ConnectionError(e)
    if len(body) > limit:
        raise ValueError("too large")
    return body


def usable(entry):
    """A catalogue entry this version can work with. Everything else is left out, not repaired."""
    try:
        return bool(ID.fullmatch(entry["id"]) and isinstance(entry["name"], str) and entry["name"] and isinstance(entry["monogram"], str) and entry["api"] <= API and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
                    and re.fullmatch(r"\d+\.\d+\.\d+", entry["version"]) and isinstance(entry["hosts"], list) and entry["hosts"] and all(HOST.fullmatch(h) for h in entry["hosts"])
                    and isinstance(entry.get("resources", []), list) and all(HOST.fullmatch(h) for h in entry.get("resources", []))
                    and isinstance(entry.get("provides", []), list)
                    and isinstance(entry["description"], dict) and all(isinstance(v, str) for v in entry["description"].values()) and entry["status"] in ("verified", "unverified"))
    except (KeyError, TypeError):
        return False


def _icon(source, entry):
    """The logo of an entry as a data URL, or None. It is only an ornament: nothing about it is an error."""
    try:
        path, checksum = entry["icon"]["path"], entry["icon"]["sha256"]
        if path != f"icons/{entry['id']}.png":
            return None
        if checksum not in _icons:
            if local_source():
                with open(os.path.join(source, path), "rb") as f:
                    body = f.read(ICON_BYTES + 1)
            else:
                body = _get(f"https://raw.githubusercontent.com/{source}/main/{path}", ICON_BYTES)
            if len(body) > ICON_BYTES or not body.startswith(PNG) or hashlib.sha256(body).hexdigest() != checksum:
                return None
            _icons[checksum] = "data:image/png;base64," + base64.b64encode(body).decode("ascii")
        return _icons[checksum]
    except Exception:       # urllib3 raises its own errors while reading
        return None


def _downloads(repo):
    """How often each file was fetched, counted by GitHub over all versions. Empty if GitHub does not say."""
    out = {}
    try:
        for release in json.loads(_get(f"https://api.github.com/repos/{repo}/releases?per_page=100")):
            for asset in release.get("assets", []):
                out[asset["name"]] = out.get(asset["name"], 0) + int(asset["download_count"])
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {}
    return out


def catalogue(fresh=False):
    """The entries of the shop. Raises PluginError if it cannot be reached."""
    source = local_source() or repository()
    if not source:
        return []
    with _lock:
        if not fresh and _cache["source"] == source and time.time() - _cache["at"] < CACHE_S:
            return _cache["data"]
        try:
            if local_source():
                with open(os.path.join(source, "index.json"), encoding="utf-8") as f:
                    raw, counts = json.load(f), {}
            else:
                raw, counts = json.loads(_get(f"https://raw.githubusercontent.com/{source}/main/index.json")), _downloads(source)
            if not isinstance(raw["plugins"], list):
                raise ValueError("no list")
            entries = [e for e in raw["plugins"] if usable(e)]
        except (OSError, ValueError, KeyError, TypeError, RecursionError):      # requests' errors are OSErrors
            raise PluginError(t("plug.unreachable"))
        with ThreadPoolExecutor(8) as pool:
            icons = list(pool.map(lambda e: _icon(source, e), entries))
        data = [{**e, "icon": icon, "downloads": counts.get(f"{e['id']}.js")} for e, icon in zip(entries, icons)]
        _cache.update(at=time.time(), source=source, data=data)
        return data


# ---------------------------------------------------------------- installed

def _folder(plugin_id):
    if not ID.fullmatch(plugin_id or ""):
        raise PluginError(t("plug.unknown"))
    return os.path.join(paths.plugins_dir(), plugin_id)


def manifest(plugin_id):
    try:
        with open(os.path.join(_folder(plugin_id), "manifest.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise PluginError(t("plug.unknown"))


def installed():
    root, out = paths.plugins_dir(), []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        if ID.fullmatch(name) and os.path.exists(os.path.join(root, name, "manifest.json")):
            out.append(manifest(name))
    return out


def code(plugin_id):
    """The program, or an error if it is no longer what was installed."""
    m = manifest(plugin_id)
    with open(os.path.join(_folder(plugin_id), "plugin.js"), "rb") as f:
        body = f.read()
    if hashlib.sha256(body).hexdigest() != m["sha256"]:
        raise PluginError(t("plug.changed", name=m["name"]))
    return body.decode("utf-8")


def install(plugin_id):
    """Installs or updates to the version in the catalogue."""
    folder = _folder(plugin_id)
    entry = next((e for e in catalogue(fresh=True) if e["id"] == plugin_id), None)
    if not entry:
        raise PluginError(t("plug.unknown"))
    try:
        if local_source():
            with open(os.path.join(local_source(), "plugins", f"{plugin_id}.js"), "rb") as f:
                body = f.read()
        else:
            body = _get(f"https://github.com/{repository()}/releases/download/{plugin_id}-{entry['version']}/{plugin_id}.js")
    except OSError:
        raise PluginError(t("plug.no_file"))
    except ValueError:                  # more than _get takes at all
        raise PluginError(t("plug.too_big"))
    if len(body) > MAX_BYTES:
        raise PluginError(t("plug.too_big"))
    if hashlib.sha256(body).hexdigest() != entry["sha256"]:
        raise PluginError(t("plug.checksum"))
    paths.ensure_dir(paths.plugins_dir())
    fresh = folder + ".new"
    shutil.rmtree(fresh, ignore_errors=True)
    os.makedirs(fresh, 0o700)
    with open(os.path.join(fresh, "plugin.js"), "wb") as f:
        f.write(body)
    with open(os.path.join(fresh, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in entry.items() if k != "downloads"}, f, ensure_ascii=False, indent=1)
    shutil.rmtree(folder, ignore_errors=True)
    system.replace(fresh, folder)
    return entry


def remove(plugin_id):
    """Takes the plugin away. What it fetched stays in the depot."""
    manifest(plugin_id)
    shutil.rmtree(_folder(plugin_id))
