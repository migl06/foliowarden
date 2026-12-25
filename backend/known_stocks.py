"""The user's own names for stocks, so that fetching a depot and searching find them faster."""
import json
import logging
import os

import paths

logger = logging.getLogger(__name__)


def _known_symbols():
    """The user's own alias table, optional: {"PART OF THE NAME": {"symbol", "isin", "name"}} in known_stocks.json of the profile."""
    try:
        with open(os.path.join(paths.profile_dir(), "known_stocks.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        logger.warning(f"known_stocks.json is not readable: {e}")
        return {}


KNOWN_SYMBOLS = _known_symbols()
