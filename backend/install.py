"""Writes the systemd user units for this project folder from the templates in systemd/. Shows everything first.

    ./depotlive.sh install              show, ask, write, reload systemd
    ./depotlive.sh install --dry-run    only show
    ./depotlive.sh install --yes        write without asking

Nothing is enabled or started. The timer of the daily round is only written with a complete trading profile (its time is private).
"""
import argparse
import difflib
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import paths  # noqa: E402
import rulebook  # noqa: E402

SIM_TIMER = "depotlive-sim.timer"


def unit_dir():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "systemd", "user")


def _plain(text):
    return text.replace("%", "%%")      # % starts a placeholder of systemd


def _word(text):
    """One word of a command or environment line."""
    text = _plain(text)
    if not re.search(r"""[\s"'\\]""", text):
        return text
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render(template, root, port=8642, home=None):
    out = []
    for line in template.splitlines():
        key, eq, value = line.partition("=")
        values = {"@ROOT@": root, "@PYTHON@": os.path.join(root, ".venv", "bin", "python"), "@PORT@": str(port)}
        if key == "ExecStart":
            line = key + eq + " ".join(w if "@" not in w else _word(_fill(w, values)).replace("$", "$$") for w in value.split(" "))
        else:
            line = _fill(line, {k: _plain(v) for k, v in values.items()})
        out.append(line)
        if line == "[Service]" and home:
            out.append("Environment=" + _word(f"DEPOTLIVE_HOME={home}"))
    return "\n".join(out) + "\n"


def _fill(text, values):
    return re.sub("|".join(values), lambda m: values[m.group()], text)


def units(root=paths.ROOT):
    """{file name: content} for this folder, and notes about what is left out."""
    port = int(os.environ.get("DEPOTLIVE_PORT") or 8642)
    home = os.environ.get("DEPOTLIVE_HOME")
    home = os.path.abspath(os.path.expanduser(home)) if home else None
    source, out, notes = os.path.join(root, "systemd"), {}, []
    for name in sorted(os.listdir(source)):
        with open(os.path.join(source, name), encoding="utf-8") as f:
            out[name] = render(f.read(), root, port, home)
    problem = rulebook.problem()
    if problem:
        notes.append(f"Ohne {SIM_TIMER} (Timer der täglichen Runde): {problem}")
    else:
        out[SIM_TIMER] = rulebook.TIMER.format(at=rulebook.engine("round_time")) + "\n"
    return out, notes


def state(path, text):
    """What writing `text` to `path` would do, and the changed lines."""
    if not os.path.lexists(path):
        return "neu", text.splitlines()
    try:
        with open(path, encoding="utf-8") as f:
            old = f.read()
    except OSError:
        old = ""
    link = os.path.islink(path)
    if old == text and not link:
        return "unverändert", []
    label = f"ersetzt die Verknüpfung auf {os.path.realpath(path)}" if link else "ändert die vorhandene Datei"
    return label, list(difflib.unified_diff(old.splitlines(), text.splitlines(), "bisher", "neu", lineterm="", n=1))


def write(path, text):
    """Replaces the file itself; a symlink is not followed, so the file it points to stays as it is."""
    tmp = path + ".neu"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="depotlive.sh install", description="Legt die systemd-Benutzerdienste für diesen Ordner an.")
    ap.add_argument("--dry-run", action="store_true", help="nur zeigen")
    ap.add_argument("--yes", action="store_true", help="ohne Rückfrage schreiben")
    args = ap.parse_args(argv)
    files, notes = units()
    target = unit_dir()
    print(f"Projektordner: {paths.ROOT}\nZiel: {target}")
    changed = {}
    for name, text in files.items():
        label, lines = state(os.path.join(target, name), text)
        print(f"\n=== {name}: {label}")
        for line in lines:
            print("    " + line)
        if label != "unverändert":
            changed[name] = text
    for note in notes:
        print("\n" + note)
    if not os.path.exists(os.path.join(paths.ROOT, ".venv", "bin", "python")):
        print("\nAchtung: .venv fehlt in diesem Ordner, zuerst ./start.sh ausführen.")
    if args.dry_run:
        print("\nProbelauf: nichts geschrieben.")
        return 0
    if not changed:
        print("\nAlles ist schon eingerichtet.")
        return 0
    if not args.yes:
        try:
            answer = input(f"\n{len(changed)} Datei(en) schreiben? [j/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("j", "ja", "y"):
            print("Abgebrochen, nichts geschrieben.")
            return 1
    os.makedirs(target, exist_ok=True)
    for name, text in changed.items():
        write(os.path.join(target, name), text)
    if subprocess.run(["systemctl", "--user", "daemon-reload"]).returncode:
        print("Geschrieben, aber systemd ließ sich nicht neu laden: systemctl --user daemon-reload")
        return 1
    timers = [n for n in files if n.endswith(".timer")]
    print("\nGeschrieben. Nichts wurde aktiviert. Die App startet mit ./depotlive.sh, Zeitpläne schaltest du selbst ein:")
    for name in timers:
        print(f"  systemctl --user enable --now {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
