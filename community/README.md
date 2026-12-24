# Community extensions

A list of extensions for FolioWarden, such as broker connectors or agents. The code of an extension lives in the repository of
its author; this folder only holds one entry per extension.

> [!IMPORTANT]
> **The interface for extensions is not built yet.** FolioWarden cannot load or run any extension today. The format below is a
> draft and may change. There are no entries yet.

## Layout

| Path | Content |
|---|---|
| `schema.json` | the format of an entry ([JSON Schema](https://json-schema.org)) |
| `extensions/<id>.json` | one entry per extension |
| `examples/` | examples to copy. They are not real extensions |

## An entry

| Field | Meaning |
|---|---|
| `id` | short name in lower case, the same as the file name |
| `name`, `description` | what people read |
| `kind` | `connector` (reads a broker or bank) or `agent` |
| `repository` | where the code is, `https` |
| `author` | name or GitHub account |
| `version` | the listed version |
| `permissions` | `access`: what it may do with your data; `hosts`: the servers it talks to |
| `checksum` | SHA-256 of the release file of exactly this version |
| `status` | `unverified` or `verified` |

Example: [`examples/example-connector.json`](examples/example-connector.json) (invented; its links lead nowhere).

## Submitting

1. Open an issue, then copy the example to `extensions/<id>.json` and fill it in. Leave out the field `example`.
2. Check it: `.venv/bin/python -W ignore -m unittest tests.test_community`
3. Open a pull request. Automatic checks run on every change.

A new entry is always `unverified`. Only the maintainer, or a reviewer the maintainer names, sets `verified`. It means that
exactly this version with this checksum was looked at, not that it is safe in every respect. A new version starts as
`unverified` again.
