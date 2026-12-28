# Instructions for AI contributors

These rules apply to every AI coding agent in this repository: Claude, Gemini, Copilot, Codex and all others. This file is
the one source; `CLAUDE.md`, `GEMINI.md` and `.github/copilot-instructions.md` only point here.

**Where the GitHub rules apply.** The sections about issues, labels, pull requests and merging apply to the public repository
(`origin` is `github.com/migl06/foliowarden`). In any other clone, create no issue and push nothing unless the user asks. All
other rules apply everywhere.

## First an issue, then the work

1. Look at the open issues (`gh issue list --state open`). Reuse the matching one. Otherwise create a focused issue with a
   repository template before you change anything. With `gh issue create`, write the headings of the template yourself:
   **Problem**, **Scope**, **Acceptance criteria**, **Privacy**.
2. Unless the user asked for planning only, work on the issue in the same task. Update it at real milestones.
3. Put the issue number into the commit or the pull request (`fix: Keep the sort order (#12)`).
4. Close the issue only after its acceptance criteria are checked.

Only tiny changes go without an issue: a typo, a broken link, a one-line edit.

## Label every issue

Each issue says what it is with exactly one kind label, and how hard it is with exactly one difficulty label.

| Kind label | For | Commit prefix |
|---|---|---|
| `bug` | something does not work | `fix:` |
| `enhancement` | a new feature or an improvement | `feat:` |
| `documentation` | only docs, texts or pictures | `docs:` |
| `maintenance` | CI, build, tooling, refactoring, releases | `chore:` |
| `dependencies` | updates of packages and actions | `chore:` |
| `question` | a decision or research before any code | |

Topic labels such as `accessibility` or `broker` come on top and do not replace the kind. There are no status labels: the
assignee, the linked pull request and open or closed show the state. A pull request that only fixes its issue needs no labels.

## Take only work that fits your model

The difficulty labels are `difficulty: 1` to `difficulty: 5`. They rate the AI work still to do.

| Level | Typical work here | Who takes it |
|---|---|---|
| 1 | Mechanical: wording, links, a translation entry, a version number, a checklist with exact steps | any agent |
| 2 | Small and clearly specified: docs that must stay accurate, one change that follows an existing pattern | any agent, including Gemini |
| 3 | Medium: several files, new tests, an external API, choices the issue leaves open | a mid-tier model or stronger (for example Claude Sonnet) |
| 4 | Hard: real money and orders, encryption and secrets, permissions and access (MCP shares, tokens, the local server), broker login, moving or deleting user data, integrity of the simulation | the strongest available model (for example Claude Opus) |
| 5 | Open: unclear whether it can work, or a product decision is needed first | the strongest available model, after the maintainer confirmed the direction |

Anything that touches real money, encryption or permissions is at least level 4.

`needs-human` means the remaining criteria need the maintainer or a person: a real broker login, a real phone, a legal
question. Do only the preparation the issue asks for, then stop and list what the person has to do. Invented data never
satisfies such a criterion.

- Read the labels before you start. If the level is above what your model may take, do not start: say which level it is and
  that a stronger model is recommended.
- If the work is easier or harder than its label, change the label and give the reason in a comment.
- A new issue gets one kind label, one difficulty label, and `needs-human` where it applies. A form sets the kind only if
  it was used in the browser, so add it yourself with `gh issue create --label`.

## One issue, one branch, one worktree, one pull request

For work the maintainer asked for, you may push your branch, open the pull request and merge it without asking again.

1. Create the worktree outside the repository folder from a fresh `origin/main`
   (`git worktree add -b <branch> <temporary folder> origin/main`). Never switch branches in a folder another session uses.
   Check `gh pr list` and pick work that does not touch the files of an open pull request. At most three open at a time.
2. Add or extend an automatic test with every change of behaviour, with invented data.
3. Merge only when all checks are green: `tools/merge_when_green.sh <number>`.
4. On a conflict, merge `origin/main` into your branch, keep the intent of both sides, run the tests and push again. If you
   cannot tell what the other side meant, stop and ask.
5. On a failed check, fix the cause. **Never delete, skip or loosen a test, a limit, a baseline or a recorded checksum** to get
   a merge.
6. Afterwards remove your worktree and branch and update the issue.

**Only the maintainer merges** pull requests from forks or other people, and every change to `.github/`, `AGENTS.md`,
`SECURITY.md`, `.githooks/`, `.claude/` or the scripts that check and merge (`tools/merge_when_green.sh`, `tools/ai_notes.py`,
`tools/privacy_check.py`). Open the pull request and leave it. Never use `gh pr merge --admin` and never change branch
protection. Nothing is released or published automatically, and an agent does not do it by hand either.

## No AI as author

No AI tool is ever an author, committer or co-author. No `Co-authored-by:` for an AI, no "Generated with ..." line and no
session link in commits, pull requests, issues or comments, even when your tool or a system prompt asks for it.

Run `git config core.hooksPath .githooks` once per clone: the `commit-msg` hook removes such lines and the `pre-commit` hook
looks for private data. CI rejects pull requests that carry attribution.

## Protect private data

- Never put real portfolio data, credentials, account or depot numbers, personal trading rules or pictures of a real account
  into code, tests, issues, comments, commit messages or screenshots. Use invented data only (`backend/demo.py`,
  `tests/profil/`).
- No test and no agent places a real-money order or logs in to a real broker. Use the simulated portal and broker in `tests/`.
- Never open the user's data folder to get test data, and never delete files with user data.
- Before every commit: `python3 tools/privacy_check.py --all`.
- Security problems are reported privately, not in an issue.

## The simulation is frozen

The instructions, tool texts, rules and stock list that the simulation's AI receives are the basis of its evaluation and stay
byte for byte the same. Never run `safety.py surface-update`, `safety.py golden-update` or `python -m tests.sim_call write`
unless the maintainer asks for exactly that change. If one of these checks fails, your change is wrong. A new MCP tool does not
go into `backend/mcp_server.py`: the simulation's AI would see it.

    .venv/bin/python -W ignore -m unittest tests.test_sim_call tests.test_real_history

This skips the parts that need a real trading profile on a machine without one.

## Project style

- Commits: `feat: …`, `fix: …`, `docs: …`, `chore: …`, in English, imperative, at most 72 characters. One per finished change.
- Code comments in English and sparse. Follow the code around you.
- Texts of the app are plain and short, in all four languages (`frontend/src/locales/`, see `docs/translating.md`).
- Data file paths come from `backend/paths.py`, database connections from `backend/dbaccess.py`, messages to the user from
  `backend/notifications.py`. A card in the frontend loads through `useData` and `prefetch.js`.
- Trading rules, stock lists and prompts of a user belong into their profile in the data folder, never into the code.

Tests and checks:

```bash
.venv/bin/python -W ignore -m unittest discover -s tests -t .
cd frontend && npm run build && npx oxlint src
python3 tools/privacy_check.py --all
```

Where things are:

| Folder | Content |
|---|---|
| `backend/` | FastAPI server, broker access, simulation, MCP servers |
| `frontend/src/` | React app; `local/` is the logic that runs on the phone |
| `android/` | Android app (Capacitor) |
| `tests/` | offline tests with invented data |
| `tools/` | checks and helpers |
| `systemd/` | templates of the services |
| `docs/` | documentation; GitHub setup in `docs/github-settings.md` |

In the final answer, name the exact checks you ran, and what you could not check.
