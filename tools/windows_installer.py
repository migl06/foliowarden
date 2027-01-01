#!/usr/bin/env python3
"""Builds the Windows installer (beta, untested), which needs neither Python nor Node on the PC.

    python tools/windows_installer.py payload FOLDER           puts together what the installer unpacks (any system)
    python tools/windows_installer.py setup PAYLOAD FOLDER     makes the installer of it (Windows)
    python tools/windows_installer.py lock                     writes windows-requirements.txt anew, after a change of requirements.txt

It takes the built interface from frontend/dist. Every download has a fixed version and checksum: Python and Inno Setup below, the
packages in windows-requirements.txt. What the installer does is in windows_installer.iss; .github/workflows/windows-installer.yml
builds it and tries it. --version and --quick are for that trial: an older installer, made in seconds, to update from.
"""
import argparse
import email.parser
import glob
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(ROOT, "backend"))
sys.path.append(os.path.join(ROOT, "tools"))
import appinfo  # noqa: E402
import licenses  # noqa: E402

LOCK = os.path.join(ROOT, "tools", "windows-requirements.txt")
ISS = os.path.join(ROOT, "tools", "windows_installer.iss")
PYTHON_VERSION = "3.13.17"
# the package of python.org for build systems: a whole Python that runs from any folder
PYTHON = (f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON_VERSION}/python.{PYTHON_VERSION}.nupkg",
          "dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5")
INNO = ("https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe",
        "a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c")
# files of the repository the running app reads; frontend/dist comes on top
APP = re.compile(r"backend/|example_profile/|tax-profiles/|third_party/|frontend/src/.*(\.json|LICENSE\.md)$|(VERSION|LICENSE|foliowarden\.ps1)$"
                 r"|fastlane/metadata/android/en-US/images/icon\.png$")
LEFT_OUT = ("include/", "libs/", "Lib/ensurepip/", "Lib/idlelib/", "Lib/tkinter/", "Lib/turtledemo/", "Lib/test/", "Lib/site-packages/")
PIP = ("--no-deps", "--platform", "win_amd64", "--python-version", PYTHON_VERSION.rsplit(".", 1)[0], "--only-binary=:all:",
       "--disable-pip-version-check")
# parts of Microsoft's C++ runtime that a fresh Windows lacks; GitHub's Windows has them and would not notice
RUNTIME = re.compile(r"(msvcp|vcruntime|vcomp|concrt|vccorlib)\d+(_\w+)?\.dll")
# Python runs this at its start, before the program. site.py itself cannot be changed: it is built into python313.dll
ONLY_OWN = '''"""Packages the user installed for another Python 3.13 must not come before those of the app, as in a virtual environment."""
import os
import site
import sys

own = os.path.normcase(sys.prefix)
sys.path[:] = [p for p in sys.path if os.path.normcase(p) == own or os.path.normcase(p).startswith(own + os.sep)]
site.ENABLE_USER_SITE = False
'''
LONGEST = 170                   # of a path inside the folder of the app: Windows allows 259 in all


class Refused(Exception):
    pass


def fetch(source):
    url, expected = source
    with urllib.request.urlopen(url, timeout=120) as r:
        data = r.read()
    found = hashlib.sha256(data).hexdigest()
    if found != expected:
        raise Refused(f"{url}: the checksum is {found}, not {expected}")
    return data


# ---------- packages ----------
def wanted(text):
    """["name==version"] of requirements.txt for Windows, without the package of this repository."""
    out = []
    for line in text.splitlines():
        line, _, marker = (part.strip() for part in line.split("#")[0].partition(";"))
        if not line or line.startswith("./"):
            continue
        system = re.fullmatch(r'sys_platform == "(\w+)"', marker) if marker else None
        if marker and not system or not re.fullmatch(r"[\w.-]+==[\w.+!-]+", line):
            raise Refused(f"requirements.txt: cannot read {line!r} {marker!r}")
        if not system or system[1] == "win32":
            out.append(line)
    return out


def not_listed(metadata, names):
    """What the packages need on Windows and the list lacks: pip works that out for the system it runs on, not for another one.
    metadata: the METADATA of each package."""
    from pip._vendor.packaging.requirements import Requirement
    system = {"sys_platform": "win32", "platform_system": "Windows", "os_name": "nt", "platform_machine": "AMD64", "extra": "",
              "python_version": PYTHON_VERSION.rsplit(".", 1)[0], "python_full_version": PYTHON_VERSION}
    have = {licenses._normal(name): version for name, _, version in (n.partition("==") for n in names)}
    for text in metadata:
        fields = email.parser.HeaderParser().parsestr(text)
        for needed in map(Requirement, fields.get_all("Requires-Dist") or []):
            if needed.marker and not needed.marker.evaluate(system):
                continue
            version = have.get(licenses._normal(needed.name))
            if not version or not needed.specifier.contains(version, prereleases=True):
                yield f"{fields['Name']} needs {needed}, requirements.txt has {version or 'none'}"


def metadata(wheel):
    with zipfile.ZipFile(wheel) as z:
        return z.read(next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))).decode("utf-8")


def lock():
    names = wanted(licenses.read(os.path.join(ROOT, "requirements.txt")))
    lines = ["# The packages in the Windows installer with their checksums, made from requirements.txt:",
             "#     python3 tools/windows_installer.py lock"]
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "pip", "download", "-q", *PIP, "-d", tmp, *names], check=True)
        files = {licenses._normal(os.path.basename(f).split("-")[0]): f for f in glob.glob(os.path.join(tmp, "*.whl"))}
        own = "{}=={}".format(*licenses.own_package("third_party/bleach"))
        lacking = sorted(not_listed(map(metadata, files.values()), [*names, own]))
        if lacking:
            raise Refused("\n".join(lacking))
        for name in names:
            with open(files[licenses._normal(name.split("==")[0])], "rb") as f:
                lines.append(f"{name} --hash=sha256:{hashlib.sha256(f.read()).hexdigest()}")
    with open(LOCK, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{LOCK}: {len(names)} packages")


def install_packages(site):
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *PIP, "--require-hashes", "--no-compile", "--target", site, "-r", LOCK],
                   check=True)
    for name in ("bin", "pythonwin", "win32comext"):      # starters that name the Python of this computer; parts of pywin32 nobody asks for
        shutil.rmtree(os.path.join(site, name), ignore_errors=True)
    folder = os.path.join(ROOT, "third_party", "bleach")
    name, version = licenses.own_package("third_party/bleach")
    shutil.copy2(os.path.join(folder, name + ".py"), site)
    info = os.path.join(site, f"{name}-{version}.dist-info")
    os.mkdir(info)
    with open(os.path.join(info, "METADATA"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\nLicense: AGPL-3.0-or-later\n")


# ---------- the folder ----------
def unpack_python(package, target):
    with zipfile.ZipFile(io.BytesIO(package)) as z:
        for entry in z.infolist():
            name = entry.filename.removeprefix("tools/")
            if name == entry.filename or entry.is_dir() or name.startswith(LEFT_OUT):
                continue
            path = os.path.join(target, *name.split("/"))
            if not os.path.realpath(path).startswith(os.path.realpath(target) + os.sep):
                raise Refused(f"the Python package has an odd name: {name}")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with z.open(entry) as source, open(path, "wb") as f:
                shutil.copyfileobj(source, f)
    with open(os.path.join(target, "Lib", "sitecustomize.py"), "w", encoding="utf-8", newline="\n") as f:
        f.write(ONLY_OWN)


def copy_app(target):
    tracked = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, text=True, encoding="utf-8", check=True).stdout
    for name in filter(APP.match, tracked.split("\0")):
        path = os.path.join(target, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copy2(os.path.join(ROOT, *name.split("/")), path)
    dist = os.path.join(ROOT, "frontend", "dist")
    if not os.path.isfile(os.path.join(dist, "index.html")):
        raise Refused("frontend/dist is missing: npm ci && npm run build in frontend/")
    shutil.copytree(dist, os.path.join(target, "frontend", "dist"))


def imports(data):
    """The libraries a Windows program asks for at its start, in small letters."""
    def number(at, size=4):
        return int.from_bytes(data[at:at + size], "little")
    head = number(0x3C)
    if data[:2] != b"MZ" or data[head:head + 4] != b"PE\0\0":
        raise Refused("not a Windows program")
    optional = head + 24
    table = number(optional + (120 if number(optional, 2) == 0x20B else 104))      # address of the import table, 64 or 32 bit
    first = optional + number(head + 20, 2)
    sections = [(number(at + 12), number(at + 16), number(at + 20)) for at in range(first, first + 40 * number(head + 6, 2), 40)]

    def place(address):
        for start, size, raw in sections:
            if start <= address < start + size:
                return address - start + raw
        raise Refused("damaged import table")
    found, at = set(), place(table) if table else len(data)
    while name := number(at + 12):
        start = place(name)
        found.add(data[start:data.index(b"\0", start)].decode("ascii").lower())
        at += 20
    return found


def problems(target):
    """What would only fail on somebody's PC."""
    for folder, _, names in os.walk(target):
        for name in names:
            path = os.path.join(folder, name)
            short = os.path.relpath(path, target)
            if len(short) > LONGEST:
                yield f"the path is too long: {short}"
            if name.lower().endswith((".pyd", ".dll", ".exe")):
                with open(path, "rb") as f:
                    needed = imports(f.read())
                for dll in filter(RUNTIME.fullmatch, needed):
                    if not os.path.isfile(os.path.join(target, "python", dll)):
                        yield f"{short} needs {dll}, which not every Windows has"


def payload(target):
    if os.path.exists(target) and os.listdir(target):
        raise Refused(f"{target} is not empty")
    python = os.path.join(target, "python")
    copy_app(target)
    unpack_python(fetch(PYTHON), python)
    site = os.path.join(python, "Lib", "site-packages")
    os.makedirs(site, exist_ok=True)
    install_packages(site)
    if os.name == "nt":      # Python's ready-made code; by its content, as the installer rounds the times of files
        code = [os.path.join(python, "python.exe"), "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash"]
        subprocess.run([*code, os.path.join(target, "backend")], check=True)
        subprocess.run([*code, os.path.join(python, "Lib")], stdout=subprocess.DEVNULL)      # some packages bring templates that are no code
    found = sorted(problems(target))
    if found:
        raise Refused("\n".join(found))
    files = [os.path.join(f, n) for f, _, names in os.walk(target) for n in names]
    print(f"{target}: {len(files)} files, {sum(map(os.path.getsize, files)) // 1_000_000} MB")


# ---------- the installer ----------
def compiler(folder):
    setup = os.path.join(folder, "innosetup.exe")
    with open(setup, "wb") as f:
        f.write(fetch(INNO))
    target = os.path.join(folder, "inno")
    subprocess.run([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/CURRENTUSER", "/PORTABLE=1", f"/DIR={target}",
                    f"/LOG={os.path.join(folder, 'innosetup.log')}"], check=True, timeout=300)
    return os.path.join(target, "ISCC.exe")


def compiler_arguments(source, out, version, quick=False):
    if not re.fullmatch(r"\d{1,5}(\.\d{1,5}){2}", version):
        raise Refused(f"{version!r} is no version like 1.2.3")
    return [f"/DAppName={appinfo.NAME}", f"/DAppVersion={version}", f"/DPayload={source}", f"/O{out}", *(["/DQuick"] if quick else []), ISS]


def setup(source, out, version=None, quick=False):
    source, out = os.path.abspath(source), os.path.abspath(out)
    arguments = compiler_arguments(source, out, version or licenses.read(os.path.join(ROOT, "VERSION")).strip(), quick)
    if not os.path.isfile(os.path.join(source, "python", "python.exe")):
        raise Refused(f"{source} is no folder made by the command payload")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        subprocess.run([compiler(tmp), "/Q", *arguments], check=True)
    checksums(out)


def checksums(out):
    names = sorted(n for n in os.listdir(out) if n.endswith(".exe"))
    with open(os.path.join(out, "SHA256SUMS"), "w", encoding="utf-8", newline="\n") as sums:
        for name in names:
            with open(os.path.join(out, name), "rb") as f:
                line = f"{hashlib.file_digest(f, 'sha256').hexdigest()}  {name}"
            sums.write(line + "\n")
            print(line)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("lock")
    commands.add_parser("payload").add_argument("folder")
    make = commands.add_parser("setup")
    make.add_argument("payload")
    make.add_argument("folder")
    make.add_argument("--version")
    make.add_argument("--quick", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "lock":
            lock()
        elif args.command == "payload":
            payload(os.path.abspath(args.folder))
        else:
            setup(args.payload, args.folder, args.version, args.quick)
    except (Refused, licenses.Missing, OSError, subprocess.SubprocessError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
