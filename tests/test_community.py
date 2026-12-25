"""The entries in community/ follow community/schema.json."""
import json
import os
import unittest

import jsonschema

from tests import ROOT

COMMUNITY = os.path.join(ROOT, "community")


def read(*path):
    with open(os.path.join(COMMUNITY, *path), encoding="utf-8") as f:
        return json.load(f)


class Entries(unittest.TestCase):
    def test_every_entry_follows_the_schema(self):
        schema = read("schema.json")
        jsonschema.Draft202012Validator.check_schema(schema)
        for folder in ("examples", "extensions"):
            for name in sorted(os.listdir(os.path.join(COMMUNITY, folder))):
                if name == ".gitkeep":
                    continue
                with self.subTest(entry=f"{folder}/{name}"):
                    entry = read(folder, name)
                    jsonschema.validate(entry, schema)
                    self.assertEqual(name, entry["id"] + ".json")
                    # an example is marked as one, a listed extension is not an example
                    self.assertEqual(entry.get("example", False), folder == "examples")


if __name__ == "__main__":
    unittest.main()
