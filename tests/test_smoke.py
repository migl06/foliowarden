"""The check after a restart asks only what answers without being told anything."""
import unittest

from tests import support

import main
import smoke


class Endpoints(support.TempDb):
    def test_what_needs_a_value_is_left_out(self):
        asked = smoke.endpoints(main.app.openapi())
        self.assertNotIn("/api/documents/open", asked)
        self.assertLessEqual({"/api/portfolio", "/api/documents", "/api/transactions", "/api/lock"}, set(asked))

    def test_an_optional_value_does_not_matter(self):
        get = lambda *needed: {"get": {"parameters": [{"name": f"p{i}", "in": "query", "required": r} for i, r in enumerate(needed)]}}
        spec = {"paths": {"/none": {"get": {}}, "/optional": get(False), "/needed": get(False, True), "/post": {"post": {}}, "/{x}": {"get": {}}}}
        self.assertEqual(smoke.endpoints(spec), ["/none", "/optional"])


if __name__ == "__main__":
    unittest.main()
