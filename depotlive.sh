#!/usr/bin/env bash
# The old name of foliowarden.sh, kept so that existing menu entries, links and habits go on working.
echo "Hinweis: depotlive.sh heißt jetzt foliowarden.sh, der alte Name leitet nur noch weiter." >&2
exec "$(dirname "$(readlink -f "$0")")/foliowarden.sh" "$@"
