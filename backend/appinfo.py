"""The visible name of the app. The one place is frontend/src/appname.json; change it with tools/rename_app.py."""
import json
import os

FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "frontend", "src", "appname.json")

with open(FILE, encoding="utf-8") as _f:
    _data = json.load(_f)
NAME = _data["name"]
SLUG = _data["slug"]      # lower case, in web addresses
