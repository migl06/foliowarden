"""Safety net for the depot database: consistent backups, rotation, integrity checks, restore, and a "golden replay"
that pins how past Sim-Depot entries are evaluated, so a code change can never silently alter old results.

Command line (stop the server before `restore`):
    python backend/safety.py backup            # backup now (reason "manuell")
    python backend/safety.py check             # integrity, sim ledger vs. backups, golden replay
    python backend/safety.py check <file>      # is this backup intact? Encrypted or not
    python backend/safety.py profile           # does a running simulation have its trading profile? (asked before a restart)
    python backend/safety.py list              # existing backups
    python backend/safety.py maintain          # what sim_watch runs: backup (hourly) + check + advance golden
    python backend/safety.py restore <file>    # put a backup back (the current DB is saved first). It takes on the kind and key of the
                                               # data folder; on a new computer it asks for the recovery code
    python backend/safety.py golden-update     # accept the current replay of the sim ledger as the new reference
    python backend/safety.py surface-update    # accept the current instructions/tools/rules of the AI agent as the new reference
"""
import hashlib
import json
import logging
import os
import shutil
import socket
import sys
import time
import urllib.parse
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backup_place  # noqa: E402
import database  # noqa: E402
import datakey  # noqa: E402
import dbaccess  # noqa: E402
import paths  # noqa: E402
import i18n  # noqa: E402
import rulebook  # noqa: E402
import system  # noqa: E402
from i18n import msg, t  # noqa: E402

logger = logging.getLogger(__name__)

KEEP_ALL_HOURS = 24          # every backup of the last day
KEEP_DAILY_DAYS = 30         # then one per day
KEEP_PRE_OP_DAYS = 14        # "vor-..." backups (before a sync, a restore, ...) are kept longer; after that one per month
_STATUS_CACHE = {"time": 0.0, "data": None}


# ---------------------------------------------------------------- paths

def backup_dir():
    return paths.backup_dir(database.DB_PATH)


def copy_path():
    """The second database next to the live one: always the latest good backup, under a fixed name."""
    return paths.copy_path(database.DB_PATH)


def golden_path():
    return paths.golden_path(database.DB_PATH)


# ---------------------------------------------------------------- facts about a database file

def _ledger_tables(conn):
    """{book: table} of every sim ledger in the database (ki, regel and, once set up, live), found by name so a new book is
    covered by the backups and checks without touching this file."""
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'sim_ledger%' ORDER BY name")]
    return {("ki" if n == "sim_ledger" else n[len("sim_ledger_"):]): n for n in names}


def _scalar(conn, sql, default=0):
    try:
        row = conn.execute(sql).fetchone()
        return row[0] if row and row[0] is not None else default
    except dbaccess.Error:
        return default


def facts(path):
    """Row counts and the head of each sim ledger. Written next to every backup and compared against later."""
    conn = dbaccess.connect(path, readonly=True)
    try:
        out = {"positions": _scalar(conn, "SELECT COUNT(*) FROM positions"),
               "transactions": _scalar(conn, "SELECT COUNT(*) FROM transactions"),
               "settings": _scalar(conn, "SELECT COUNT(*) FROM settings"), "ledgers": {}}
        for t in _ledger_tables(conn).values():
            n = _scalar(conn, f"SELECT COUNT(*) FROM {t}")
            head = conn.execute(f"SELECT id, hash FROM {t} ORDER BY id DESC LIMIT 1").fetchone() if n else None
            out["ledgers"][t] = {"count": n, "last_id": head[0] if head else 0, "last_hash": head[1] if head else ""}
        return out
    finally:
        conn.close()


def _head_matches(conn, table, head):
    try:
        row = conn.execute(f"SELECT hash FROM {table} WHERE id = ?", (head["last_id"],)).fetchone()
    except dbaccess.Error:
        return False
    return bool(row) and row[0] == head["last_hash"]


def _score(f):
    return f["transactions"] + f["positions"] + sum(v["count"] for v in f["ledgers"].values())


# ---------------------------------------------------------------- backups

def _manifest_of(db_file):
    try:
        with open(db_file[:-3] + ".json", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def list_backups():
    d = backup_dir()
    if not os.path.isdir(d):
        return []
    out = []
    for name in sorted(os.listdir(d)):
        if name.startswith("depot-") and name.endswith(".db"):
            path = os.path.join(d, name)
            m = _manifest_of(path) or {}
            out.append({"file": name, "path": path, "time": datetime.fromtimestamp(os.path.getmtime(path)),
                        "reason": m.get("reason", ""), "suspect": bool(m.get("suspect")), "facts": m.get("facts"),
                        "size": os.path.getsize(path)})
    return sorted(out, key=lambda b: (b["time"], b["file"]))


def backup(reason="manuell", min_interval_s=0, second_place=True):
    """Consistent copy of the live database (SQLite online backup, safe while the server writes). Returns the new
    file's path, or None if skipped (a backup younger than min_interval_s exists) or the database is missing.
    second_place: also start copying it there (backup_place.py), without waiting."""
    src_path = database.DB_PATH
    if not os.path.exists(src_path):
        return None
    existing = list_backups()
    if min_interval_s and existing and (datetime.now() - max(b["time"] for b in existing)).total_seconds() < min_interval_s:
        return None
    paths.ensure_dir(backup_dir())
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_reason = "".join(c if c.isalnum() or c == "-" else "-" for c in reason)[:30] or "auto"
    final = os.path.join(backup_dir(), f"depot-{stamp}-{safe_reason}.db")
    tmp = final + ".tmp"
    src = dbaccess.connect(src_path, timeout=30)
    dst = dbaccess.connect(paths.ensure_private_file(tmp), same_as=src_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    probe = dbaccess.connect(tmp)
    try:
        ok = probe.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        probe.close()
    if not ok:
        os.remove(tmp)
        raise RuntimeError(t("check.backup_broken"))
    f = facts(tmp)
    # a backup that holds clearly less than the best earlier one is kept, but marked, and never preferred by the rotation
    best = max((b["facts"] for b in existing if b["facts"] and not b["suspect"]), key=_score, default=None)
    suspect = bool(best) and (f["transactions"] < best["transactions"] * 0.8 or (best["positions"] and not f["positions"])
                              or any(f["ledgers"].get(t, {}).get("count", 0) < best["ledgers"].get(t, {}).get("count", 0)
                                     for t in set(f["ledgers"]) | set(best["ledgers"])))
    system.replace(tmp, final)
    with open(paths.ensure_private_file(final[:-3] + ".json"), "w", encoding="utf-8") as fh:
        json.dump({"created": datetime.now().isoformat(timespec="seconds"), "reason": reason, "suspect": suspect, "facts": f}, fh, indent=1)
    if suspect:
        logger.warning(t("check.suspect", file=os.path.basename(final)))
    else:   # a wiped or damaged database never replaces the good second copy
        shutil.copyfile(final, paths.ensure_private_file(copy_path() + ".tmp"))
        system.replace(copy_path() + ".tmp", copy_path())
    if dbaccess.is_encrypted(src_path):
        datakey.copy_to_backups(src_path)
    rotate()
    if second_place:
        try:
            backup_place.start()
        except Exception as e:      # the backup itself is there
            logger.warning("Second place for backups: %s", e)
    return final


def resolve(file):
    """The path of a backup given by its name or path."""
    path = file if os.path.isabs(file) or os.path.exists(file) else os.path.join(backup_dir(), file)
    if not os.path.exists(path) or not os.path.getsize(path):
        raise FileNotFoundError(path)
    return path


def check_file(path):
    """Is this backup intact? Its pages, the checksum chain of the simulation and what was noted when it was made."""
    import simulation
    problems, now = [], None
    try:
        conn = dbaccess.connect(urllib.parse.quote(path), readonly=True)
        try:
            result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            conn.close()
        if result != "ok":
            problems.append(msg("safety.damaged", result=result))
        else:
            now = facts(urllib.parse.quote(path))
            for book, rows in _read_ledgers(urllib.parse.quote(path)).items():
                chain = simulation.verify_chain(rows)
                if not chain["ok"]:
                    problems.append(msg("safety.chain", book=book, id=chain["broken_at_id"]))
            noted = (_manifest_of(path) or {}).get("facts")
            if noted and noted != now:
                problems.append(msg("safety.file_differs"))
    except dbaccess.Error as e:
        problems.append(msg("safety.damaged", result=str(e)))
    return {"encrypted": dbaccess.is_encrypted(path), "facts": now, "problems": problems}


def _other_kind(path):
    """Is the backup unencrypted while the database is encrypted, or the other way round?"""
    return dbaccess.is_plain(path) if dbaccess.is_encrypted(database.DB_PATH) else dbaccess.is_encrypted(path)


def rotate(now=None):
    """Keeps: everything of the last 24 h, one per day for 30 days (the fullest one, so a wiped database cannot replace a
    good backup), one per month forever, and pre-operation backups for 14 days. Never touches the newest 5, nor backups from before a
    change between unencrypted and encrypted: only the user deletes those (encrypt_data.py)."""
    now = now or datetime.now()
    backups = [b for b in list_backups() if not _other_kind(b["path"])]
    keep = {b["file"] for b in backups[-5:]}

    def best(group):
        return max(group, key=lambda b: (not b["suspect"], _score(b["facts"]) if b["facts"] else 0, b["time"]))

    buckets = {}
    for b in backups:
        age = now - b["time"]
        if age <= timedelta(hours=KEEP_ALL_HOURS) or (b["reason"].startswith("vor-") and age <= timedelta(days=KEEP_PRE_OP_DAYS)):
            keep.add(b["file"])
        buckets.setdefault(("d", b["time"].strftime("%Y-%m-%d")) if age <= timedelta(days=KEEP_DAILY_DAYS) else ("m", b["time"].strftime("%Y-%m")), []).append(b)
    keep |= {best(g)["file"] for g in buckets.values()}
    for b in backups:
        if b["file"] not in keep:
            for ext in (".db", ".json"):
                try:
                    os.remove(b["path"][:-3] + ext)
                except OSError:
                    pass


def _unlock(path, ask):
    """On a new computer the key of a backup is only behind the recovery code."""
    for attempt in range(3):
        found = dbaccess.problem(path, prompt=bool(ask))
        if not found:
            return
        if found.kind != "missing" or not ask:
            raise found
        try:
            datakey.recover(path, ask(t("crypt.ask_code") + " "))
        except ValueError as e:
            print(e)
    raise dbaccess.problem(path) or RuntimeError(t("key.code_wrong"))


def restore(file, force=False, ask=None):
    """Puts a backup back as the live database. The current database is saved first (reason vor-restore). The database keeps its kind
    and key, whatever those of the backup are. ask(question) gets the recovery code if the keyring does not have the key."""
    path = resolve(file)
    if not force:
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", int(os.environ.get("DEPOTLIVE_PORT", "8642")))) == 0:
                raise RuntimeError(t("check.server_running"))
    live = database.DB_PATH
    _unlock(path, ask)
    probe = dbaccess.connect(urllib.parse.quote(path), readonly=True)
    try:
        if probe.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError(t("check.backup_damaged"))
    finally:
        probe.close()
    try:
        backup("vor-restore")
    except Exception as e:  # a damaged live database is exactly why one restores
        logger.warning(t("check.not_saved_first", error=e))
    found = database.problem()
    if found and found.kind == "wrong":      # SQLCipher cannot write into a file it cannot read: it is put aside, not deleted
        aside = f"{live}.defekt-{datetime.now():%Y%m%d-%H%M%S}"
        for end in ("-journal", "-wal", ""):
            if os.path.exists(live + end):
                system.replace(live + end, aside + end)
    source, tmp = path, live + ".zurueck"
    dst = dbaccess.connect(database.db_file(), timeout=30)
    try:
        key = getattr(dst, "key", None)
        if key != (dbaccess.key_of(path) if dbaccess.is_encrypted(path) else None):      # pages are copied as they are: convert first
            source = tmp
            if os.path.exists(tmp):
                os.remove(tmp)
            dbaccess.convert(path, tmp, key)
            dbaccess.compare(path, tmp)
        src = dbaccess.connect(urllib.parse.quote(source), readonly=True)
        try:
            src.backup(dst)
        finally:
            src.close()
    finally:
        dst.close()
        if os.path.exists(tmp):
            os.remove(tmp)
    return path


# ---------------------------------------------------------------- golden replay of the sim ledger

def _ledger_rows(conn, table):
    conn.row_factory = dbaccess.Row
    try:
        return [dict(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY id")]
    except dbaccess.Error:
        return []


def replay_summary(rows):
    """Every run of the ledger replayed with the CURRENT code, as plain JSON. Pure: no prices, no network."""
    import simulation
    out = {}
    for run_id, run_rows in simulation._runs(rows).items():
        out[str(run_id)] = json.loads(json.dumps(simulation._replay(run_rows), sort_keys=True, default=str))
    return out


def _read_ledgers(db_path):
    conn = dbaccess.connect(db_path, readonly=True)
    try:
        return {book: _ledger_rows(conn, t) for book, t in _ledger_tables(conn).items()}
    finally:
        conn.close()


def golden_update(db_path=None):
    """Accepts the current replay of the sim ledgers as the reference. Run it deliberately after a change that is meant
    to alter how old entries are evaluated; the automatic maintenance only extends it while everything still matches."""
    import simulation
    db_path = db_path or database.DB_PATH
    out = {"created": datetime.now().isoformat(timespec="seconds"), "books": {}}
    for book, rows in _read_ledgers(db_path).items():
        chain = simulation.verify_chain(rows)
        if not chain["ok"]:
            raise RuntimeError(t("check.golden_broken", book=book, message=chain["message"]))
        if rows:
            out["books"][book] = {"entries": len(rows), "last_hash": rows[-1]["hash"], "runs": replay_summary(rows)}
    with open(golden_path(), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=True)
    return {b: v["entries"] for b, v in out["books"].items()}


def check_golden(db_path=None, golden_file=None):
    """Replays the first N ledger entries (N as pinned) with the current code and compares with the stored reference.
    Returns a list of problem texts; empty if all old results are unchanged (or no reference exists yet)."""
    golden_file = golden_file or golden_path()
    if not os.path.exists(golden_file):
        return []
    with open(golden_file, encoding="utf-8") as fh:
        golden = json.load(fh)
    problems = []
    for book, rows in _read_ledgers(db_path or database.DB_PATH).items():
        g = golden.get("books", {}).get(book)
        if not g:
            continue
        n = g["entries"]
        if len(rows) < n or rows[n - 1]["hash"] != g["last_hash"]:
            problems.append(msg("safety.golden_log", book=book, n=n))
            continue
        now = replay_summary(rows[:n])
        for run_id, ref in g["runs"].items():
            cur = now.get(run_id)
            if cur != ref:
                keys = sorted(k for k in set(ref) | set(cur or {}) if (cur or {}).get(k) != ref.get(k))
                problems.append(msg("safety.golden_replay", book=book, run=run_id,
                                    fields=", ".join(keys) or msg("safety.run_missing")))
    return problems


# ---------------------------------------------------------------- what the AI agent sees

def surface_path():
    return paths.surface_path(database.DB_PATH)


def _prompt_text():
    return rulebook.require().prompt


def ai_surface():
    """Fingerprint of everything the AI agent is given: its instructions, the descriptions of its tools, the hard rules and the
    list of allowed stocks. The simulation is the evaluation basis, so none of this may change by accident (and not at all because
    a real-money depot was added)."""
    import inspect
    import mcp_server
    import simulation

    def h(text):
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    tools = {n: h(f"{inspect.signature(getattr(mcp_server, n))}\n{inspect.getdoc(getattr(mcp_server, n))}")
             for n in sorted(dir(mcp_server)) if n.startswith("sim_") and callable(getattr(mcp_server, n))}
    defaults = simulation.default_rules()
    rules = {k: v for k, v in defaults.items() if k != "universe"}
    return {"prompt": h(_prompt_text()), "tools": tools, "rules": h(json.dumps(rules, sort_keys=True)),
            "rules_text": h(json.dumps(simulation.rules_text(defaults), ensure_ascii=False)),
            "universe": h(json.dumps(defaults["universe"], sort_keys=True, default=str))}


def surface_update():
    """Accepts the current AI-facing information as the reference (do this on purpose, e.g. with a new prompt version)."""
    cur = ai_surface()
    with open(surface_path(), "w", encoding="utf-8") as fh:
        json.dump({"created": datetime.now().isoformat(timespec="seconds"), **cur}, fh, indent=1, sort_keys=True)
    return cur


def check_surface(reference_file=None):
    ref_file = reference_file or surface_path()
    if not os.path.exists(ref_file):
        return []
    with open(ref_file, encoding="utf-8") as fh:
        ref = json.load(fh)
    cur = ai_surface()
    changed = [k for k in ("prompt", "rules", "rules_text", "universe") if cur[k] != ref.get(k)]
    changed += [f"tool {t}" for t in sorted(set(cur["tools"]) | set(ref.get("tools", {}))) if cur["tools"].get(t) != ref.get("tools", {}).get(t)]
    if not changed:
        return []
    return [msg("safety.surface", changed=", ".join(changed))]


# ---------------------------------------------------------------- checks

def profile_missing(ledgers):
    """What is wrong with the trading profile if a running simulation needs it, otherwise None."""
    import simulation
    problem = rulebook.problem()
    return problem if problem and any(simulation._active_state(rows, required=False) for rows in ledgers.values()) else None


# problems of the real depot alone; every other one also stops the simulation
DEPOT_ONLY = ("safety.no_positions", "safety.fewer_transactions")


def check(with_golden=True):
    """Integrity of the live database. 'problems' mean data may be damaged or lost; 'warnings' are worth a look."""
    problems, warnings = [], []
    path = database.DB_PATH
    if not os.path.exists(path):
        return {"ok": False, "sim_ok": False, "problems": [msg("safety.no_file")], "warnings": [], "checked_at": datetime.now().isoformat(timespec="seconds")}
    conn = dbaccess.connect(path, readonly=True, timeout=30)
    try:
        res = conn.execute("PRAGMA quick_check").fetchone()[0]
        if res != "ok":
            problems.append(msg("safety.damaged", result=res))
    finally:
        conn.close()
    if not problems:
        try:
            import simulation
            ledgers = _read_ledgers(path)
            for book, rows in ledgers.items():
                chain = simulation.verify_chain(rows)
                if not chain["ok"]:
                    problems.append(msg("safety.chain", book=book, id=chain["broken_at_id"]))
            missing = profile_missing(ledgers)
            if missing:
                problems.append(msg("safety.profile", text=missing))
        except Exception as e:
            ledgers = {}
            warnings.append(msg("safety.log_unchecked", error=str(e)))
        try:   # real-money orders: every sent order needs a ledger entry, and the broker's account must match the ledger
            import broker
            problems += broker.local_problems(ledgers.get(broker.LIVE_BOOK, []))
        except Exception as e:
            warnings.append(msg("safety.orders_unchecked", error=str(e)))

        now = facts(path)
        backups = [b for b in list_backups() if b["facts"]]
        # the sim ledger only ever grows: the head of every earlier backup must still be part of it
        live = dbaccess.connect(path, readonly=True)
        try:
            mismatch = next(((t, b) for b in backups for t, head in b["facts"]["ledgers"].items()
                             if head["count"] and not _head_matches(live, t, head)), None)
        finally:
            live.close()
        if mismatch:
            problems.append(msg("safety.log_mismatch", book=mismatch[0], file=mismatch[1]["file"]))
        good = [b for b in backups if not b["suspect"]]
        if good:
            ref = max(good, key=lambda b: b["time"])["facts"]
            if ref["positions"] and not now["positions"]:
                problems.append(msg("safety.no_positions"))
            if ref["transactions"] and now["transactions"] < ref["transactions"] * 0.8:
                problems.append(msg("safety.fewer_transactions", before=ref["transactions"], now=now["transactions"]))
            elif now["transactions"] < ref["transactions"]:
                warnings.append(msg("safety.some_transactions", before=ref["transactions"], now=now["transactions"]))
        if with_golden:
            try:
                problems += check_golden()
            except Exception as e:
                warnings.append(msg("safety.replay_unchecked", error=str(e)))
            try:
                problems += check_surface() if rulebook.current() else []      # reported above if a simulation needs the profile
            except Exception as e:
                warnings.append(msg("safety.surface_unchecked", error=str(e)))
    last = max((b["time"] for b in list_backups()), default=None)
    return {"ok": not problems, "sim_ok": all(getattr(p, "key", "") in DEPOT_ONLY for p in problems),
            "problems": problems, "warnings": warnings, "last_backup": last.isoformat(timespec="seconds") if last else None,
            "backups": len(list_backups()), "checked_at": datetime.now().isoformat(timespec="seconds")}


def status(max_age_s=60):
    """Cached check() for the health endpoint."""
    if not _STATUS_CACHE["data"] or time.time() - _STATUS_CACHE["time"] > max_age_s:
        _STATUS_CACHE.update(time=time.time(), data=check())
    return _STATUS_CACHE["data"]


def sim_gate(backup_reason=None):
    """For the automatic sim jobs: True if they may write to the sim ledger. A broken ledger chain, a damaged database or a
    code change that evaluates old entries differently stops them (the check says why) instead of trading on wrong state."""
    if backup_reason:
        try:
            backup(backup_reason, min_interval_s=600)
        except Exception as e:
            logger.error("Sicherung vor %s fehlgeschlagen: %s", backup_reason, e)
    res = check()
    if not res["sim_ok"]:
        print("Sim angehalten, Datenprüfung schlägt an:\n  " + "\n  ".join(res["problems"]))
    return res["sim_ok"]


def maintain(min_backup_interval_s=3600):
    """Periodic upkeep (called by sim_watch every 15 min, and at server start): backup when due, check, extend the golden
    reference while everything matches, and notify once per new set of problems."""
    path = backup("auto", min_interval_s=min_backup_interval_s)
    res = check()
    if res["ok"]:
        try:
            ref = {}
            if os.path.exists(golden_path()):
                with open(golden_path(), encoding="utf-8") as fh:
                    ref = json.load(fh).get("books", {})
            counts = {b: len(rows) for b, rows in _read_ledgers(database.DB_PATH).items()}
            if any(counts[b] > ref.get(b, {}).get("entries", 0) for b in counts):
                golden_update()
        except Exception as e:
            logger.warning("Referenzstand nicht fortgeschrieben: %s", e)
    sig = hashlib.sha1("|".join(json.dumps(i18n.as_data(p), sort_keys=True) for p in res["problems"]).encode()).hexdigest() if res["problems"] else ""
    try:
        if sig != database.get_setting("safety_alert_sig", ""):
            database.set_setting("safety_alert_sig", sig)
            if sig:
                import notifications   # the banner in the app shows it anyway
                notifications.deliver("safety", [{"title": t("safety.alert_title"), "message": "\n".join(res["problems"])[:900],
                                                  "priority": 5, "tags": ["warning"]}])
    except Exception as e:
        logger.warning("Warnung konnte nicht gesendet werden: %s", e)
    _STATUS_CACHE.update(time=time.time(), data=res)
    return {**res, "backup": path}


# ---------------------------------------------------------------- command line

def _ask(question):
    try:
        return input(question)
    except EOFError:
        return ""


def _main(argv):
    cmd = argv[1] if len(argv) > 1 else "check"
    if cmd != "restore" and not (cmd == "check" and len(argv) > 2):      # these may be the way out
        database.require()
    if cmd == "backup":
        print(backup("manuell") or t("check.skipped"))
    elif cmd == "check" and len(argv) > 2:
        path = resolve(argv[2])
        _unlock(path, _ask)
        res = check_file(path)
        for p in res["problems"]:
            print(t("check.problem", text=p))
        print(t("check.not_ok" if res["problems"] else "check.ok"), "·", t("crypt.word_encrypted" if res["encrypted"] else "crypt.word_plain"),
              "·", json.dumps(res["facts"]))
        return 1 if res["problems"] else 0
    elif cmd == "check":
        res = check()
        for p in res["problems"]:
            print(t("check.problem", text=p))
        for w in res["warnings"]:
            print(t("check.hint", text=w))
        print(t("check.ok" if res["ok"] else "check.not_ok"), "·", t("check.backups", n=res["backups"], last=str(res["last_backup"])))
        return 0 if res["ok"] else 1
    elif cmd == "profile":
        missing = profile_missing(_read_ledgers(database.DB_PATH)) if os.path.exists(database.DB_PATH) else None
        if missing:
            print(t("check.profile", reason=missing))
            return 1
    elif cmd == "list":
        for b in list_backups():
            f = b["facts"] or {}
            print(f"{b['file']:55} {b['size'] // 1024:5} KB  {t('check.positions')} {f.get('positions', '?'):>3}  "
                  f"{t('check.transactions')} {f.get('transactions', '?'):>4}  "
                  f"{t('crypt.word_plain' if dbaccess.is_plain(b['path']) else 'crypt.word_encrypted'):19}  {t('check.suspicious') if b['suspect'] else ''}")
    elif cmd == "maintain":
        res = maintain()
        print(t("check.ok") if res["ok"] else t("check.problems", text="; ".join(res["problems"])))
        return 0 if res["ok"] else 1
    elif cmd == "restore":
        if len(argv) < 3:
            print(t("check.usage"))
            return 2
        print(t("check.restored", file=restore(argv[2], force="--force" in argv, ask=_ask)))
        if dbaccess.is_plain(database.DB_PATH):
            print(t("check.folder_plain"))
    elif cmd == "golden-update":
        print(t("check.golden_written", data=str(golden_update())))
    elif cmd == "surface-update":
        print(t("check.surface_written", data=json.dumps(surface_update(), indent=1)))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(_main(sys.argv))
    except datakey.Unavailable as e:
        sys.exit(str(e))
