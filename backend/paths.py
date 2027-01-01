"""The only place that knows where the user's data lives. Everything else asks here.

Data folder, first match wins:
    1. DEPOTLIVE_HOME from the environment
    2. data/ inside the project, if a depot database lies there (installations from before the split)
    3. ~/.local/share/depotlive, on Windows %LOCALAPPDATA%\\foliowarden (system.py)

DEPOTLIVE_DB moves the database alone; the files that belong to it (backups, references, broker files) stay beside it.
Command line:  python backend/paths.py    prints the data folder in use
"""
import os

import system

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_NAME = "depot.db"
DATA_KEY_NAME = "datakey.json"
DEMO_NAME = "demo.json"


# ---------------------------------------------------------------- folders

def project_data_dir(root=ROOT):
    return os.path.join(root, "data")


def default_dir():
    return system.default_data_dir()


def data_dir(root=ROOT):
    home = os.environ.get("DEPOTLIVE_HOME")
    if home:
        return os.path.abspath(os.path.expanduser(home))
    old = project_data_dir(root)
    # the second copy counts as well: with a lost depot.db the app must not start empty somewhere else
    if any(os.path.exists(p) for p in (os.path.join(old, DB_NAME), copy_path(os.path.join(old, DB_NAME)))):
        return old
    return default_dir()


def use_home(home):
    """Makes `home` the data folder of this process. A database moved elsewhere by DEPOTLIVE_DB does not come along. Only
    before the database module is loaded."""
    os.environ["DEPOTLIVE_HOME"] = home
    os.environ.pop("DEPOTLIVE_DB", None)


def moved_by_env():
    """The variables that put the data elsewhere, for a program that has to find the same data but is started by someone else."""
    return {k: os.path.abspath(os.path.expanduser(os.environ[k])) for k in ("DEPOTLIVE_HOME", "DEPOTLIVE_DB") if os.environ.get(k)}


def env_for(home):
    """The environment of a program that is to work on `home` and on nothing of the user's."""
    return {**os.environ, "DEPOTLIVE_HOME": home, "DEPOTLIVE_DB": ""}


def env_same(db):
    """The environment of a helper program that is to work on the same database as this process."""
    return {**os.environ, "DEPOTLIVE_DB": os.path.abspath(db)}


def pdf_dir(root=ROOT):
    """Uploaded documents and the postbox. Older installations keep them next to data/, not inside."""
    home = data_dir(root)
    return os.path.join(root if home == project_data_dir(root) else home, "pdf_uploads")


def postbox_dir():
    return os.path.join(pdf_dir(), "postbox")


def cache_dir():
    return os.path.join(data_dir(), "cache")


def profile_dir():
    """The user's private rules, stock list and instructions, see rulebook.py."""
    return os.path.join(data_dir(), "profil")


def demo_path():
    """Only in a folder made by demo.py: the invented companies and their prices."""
    return os.path.join(data_dir(), DEMO_NAME)


def app_config_path():
    """Address and window of the app, see appconfig.py."""
    return os.path.join(data_dir(), "app.json")


def browser_store_path():
    """What the interface keeps in the browser, so that it survives a change of address or browser."""
    return os.path.join(data_dir(), "browser.json")


def install_state_dir():
    """What `foliowarden.sh install` wrote and what was there before. Not part of the data."""
    return system.default_install_dir()


def plugins_dir():
    """Installed plugins, one folder each, see plugins.py."""
    return os.path.join(data_dir(), "plugins")


def tax_profiles_path():
    """Tax profiles loaded on request, see tax_profiles.py."""
    return os.path.join(data_dir(), "tax_profiles.json")


def agent_log_dir():
    return os.path.join(data_dir(), "sim_agent")


# ---------------------------------------------------------------- the database and the files beside it

def db_path():
    return os.environ.get("DEPOTLIVE_DB") or os.path.join(data_dir(), DB_NAME)


def _beside(db, name):
    return os.path.join(os.path.dirname(os.path.abspath(db)), name)


def backup_dir(db):
    return _beside(db, "backups")


def copy_path(db):
    return os.path.splitext(os.path.abspath(db))[0] + "-kopie.db"


def old_data_key_path(db, name):
    """The key file of earlier backups, once the folder has another key."""
    return os.path.join(backup_dir(db), f"datakey-{name}.json")


def backup_place_path(db):
    """The second place for backups, see backup_place.py. In no backup, so putting one back does not change it."""
    return _beside(db, "backup_place.json")


def backup_place_state_path(db):
    """How the copying to the second place went. Only the copying process writes it, and holds a lock on it meanwhile."""
    return _beside(db, "backup_place_state.json")


def restore_lock_path(db):
    """Held while a backup is put back, and by the watcher of the simulation while it works, see quiet.py."""
    return _beside(db, "restore.lock")


def conversion_dir(db):
    """Where encrypt_data.py writes the new files before it swaps them in."""
    return _beside(db, "umstellung")


def data_key_path(db):
    """Which key in the keyring opens the databases in this folder, see datakey.py."""
    return _beside(db, DATA_KEY_NAME)


def golden_path(db):
    return _beside(db, "sim_golden.json")


def surface_path(db):
    return _beside(db, "ai_surface.json")


def sim_call_path(db):
    return _beside(db, "sim_aufruf_referenz.json")


def device_sync_path(db):
    return _beside(db, "device_sync.json")


def broker_config_path(db):
    return _beside(db, "broker_live.json")


def broker_orders_path(db):
    return _beside(db, "broker_orders.db")


def saxo_token_path(db):
    """Access to Saxo's simulation for one day. Only the user writes this file, never the app, see broker_adapters/saxo.py."""
    return _beside(db, "saxo_token")


def alpaca_keys_path(db):
    """Both keys of the paper account at Alpaca, a line each. Only the user writes this file, see broker_adapters/alpaca.py."""
    return _beside(db, "alpaca_keys")


def ibkr_certificate_path(db):
    """The certificate of IBKR's gateway on this computer. Only `tools/ibkr_check.py --save-certificate` writes it, see broker_adapters/ibkr.py."""
    return _beside(db, "ibkr_gateway.pem")


def broker_lock_path(db):
    """Empty; whoever holds its lock is sending an order to the broker, see broker_adapters/common.py."""
    return _beside(db, "broker.lock")


def mcp_access_path(db):
    """Which AIs may ask for what, and the log of their questions, see mcp_access.py."""
    return _beside(db, "mcp_access.db")


def ai_provider_path(db):
    """The user's own AI provider with its key, see ai_provider.py."""
    return _beside(db, "ai_provider.json")


def ai_command_path(db):
    """The user's own AI command. Only the user writes this file, never the app, see ai_cli.py."""
    return _beside(db, "ai_command.json")


def kill_path(db):
    return _beside(db, "KILL_LIVE")


# ---------------------------------------------------------------- creating things only the user can read

def ensure_dir(path):
    """Creates the folder and its missing parents with mode 700. Existing folders keep their mode."""
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        ensure_dir(os.path.dirname(path))
        try:
            system.make_private_dir(path)
        except FileExistsError:      # another process was faster
            pass
    return path


def open_folder(db):
    """The folder with the user's data that others on this computer get into, None if there is none. The default one lies in the
    user's profile, where the system keeps them out."""
    folders = dict.fromkeys((os.path.dirname(os.path.abspath(db)), data_dir()))
    return next((f for f in folders if f != default_dir() and system.open_to_others(f)), None)


def ensure_private_file(path):
    """Creates an empty file with mode 600 if there is none. SQLite takes it as a new database and gives its journal the same
    mode. An existing file is left alone."""
    try:
        os.close(system.create_private(path))
    except FileExistsError:
        pass
    return path


def sync_dir(path):
    """After this a new or replaced name in the folder survives a power failure."""
    system.sync_dir(path)


def write_private(path, content, sync=False, check=None):
    """Replaces the file in one step, readable by the user only. sync: old or new content, also after a power failure.
    check(new file) may refuse the change with an exception."""
    ensure_dir(os.path.dirname(path))
    tmp = f"{path}.{os.getpid()}.neu"
    with open(ensure_private_file(tmp), "wb") as f:
        f.write(content.encode() if isinstance(content, str) else content)
        if sync:
            f.flush()
            os.fsync(f.fileno())
    if check:
        try:
            check(tmp)
        except BaseException:
            os.remove(tmp)
            raise
    system.replace(tmp, path)
    if sync:
        sync_dir(os.path.dirname(path) or ".")


if __name__ == "__main__":
    print(data_dir())
