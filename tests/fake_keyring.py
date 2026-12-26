"""A keyring for the tests. As a program it runs a backend script with that keyring:  python fake_keyring.py <keys.json> <script> [args]"""
import fcntl
import json
import os
import runpy
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"))
import datakey  # noqa: E402


class FakeKeyring:
    """Keeps its (invented) keys in a file, so that several processes share it. `fails`: get and set answer like a locked or missing one."""

    def __init__(self, path):
        self.path, self.fails, self.prompts = path, None, 0

    def _change(self, change, prompt=False):
        if self.fails == "locked" and prompt:
            self.prompts, self.fails = self.prompts + 1, None      # the user types the password
        if self.fails:
            raise datakey.Unavailable(self.fails)
        with open(self.path, "a+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            keys = json.loads(f.read() or "{}")
            result = change(keys)
            f.seek(0)
            f.truncate()
            json.dump(keys, f)
            return result

    def get(self, name, prompt=False):
        return self._change(lambda keys: keys.get(name), prompt)

    def set(self, name, value, prompt=False):
        self._change(lambda keys: keys.update({name: value}), prompt)

    def delete(self, name):
        self._change(lambda keys: keys.pop(name))


if __name__ == "__main__":
    datakey.store = FakeKeyring(sys.argv[1])
    if os.environ.get("FAKE_KEYRING_FAILS"):
        datakey.store.fails = os.environ["FAKE_KEYRING_FAILS"]
    sys.argv = sys.argv[2:]
    runpy.run_path(sys.argv[0], run_name="__main__")
