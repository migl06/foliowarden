# Contributing to FolioWarden

Bug reports and ideas are welcome.

**Code, translations and plugins from others are not accepted yet.** The terms in
[Rights to contributions](#rights-to-contributions) first need the maintainer's approval. Until then, please open an issue
instead of a pull request.

## Reporting bugs and ideas

- Open an issue with one of the forms (bug, feature, broker request, accessibility barrier). Questions and loose ideas go to
  GitHub Discussions.
- **Never post portfolio data, account or depot numbers, login data, trading rules or pictures of a real account.** Issues are
  public. Reproduce problems with the demo portfolio (`backend/demo.py`).
- Security problems: report them privately, see [SECURITY.md](SECURITY.md).

## Changing code

This is how a change is made, and how contributions will work once they are accepted. Nobody pushes to `main` directly. One change is one issue, one branch and one pull request.

1. **Issue first.** Look for an open one, otherwise create it and say that you are working on it. Only a typo, a broken link or
   a one-line edit goes without an issue.
2. **Fork** and create a branch: `git switch -c fix-sort-order`.
3. Turn on the hooks once per clone: `git config core.hooksPath .githooks`. They look for private data before a commit and
   remove AI attribution from commit messages.
4. Make the change. Add or extend an automatic test for every change of behaviour, with invented data.
5. Run the checks (set-up: [README](README.md#install-the-portfolio-tracker-on-linux)):

   ```bash
   .venv/bin/python -W ignore -m unittest discover -s tests -t .
   cd frontend && npm run build && npx oxlint src && cd ..
   python3 tools/privacy_check.py --all
   ```

6. **Commits** in English, imperative, at most 72 characters, with a prefix (`feat:`, `fix:`, `docs:`, `chore:`) and the issue
   number: `fix: Keep the sort order (#12)`. One commit per finished change.
7. Open a **pull request** against `main` and fill in the template.
8. All checks must be green. Only the maintainer accepts contributions: they review and merge pull requests from forks.

Also good to know:

- **The simulation is frozen.** What its AI is given (instruction, tool texts, rules, stock list) stays byte for byte the same,
  because it is the basis of its evaluation. A failing check there means the change is wrong.
- **Trading rules, stock lists and prompts of a user never belong in the code.**
- Never delete or loosen a test, a limit or a recorded checksum to get a pull request through.
- Texts of the app exist in four languages: [docs/translating.md](docs/translating.md).

## AI-assisted contributions

They are welcome and follow [AGENTS.md](AGENTS.md), which also says which difficulty of issue a model may take. **No AI
tool is named as author or co-author**, and no "generated with" line or session link belongs in commits, pull requests,
issues or comments. You are responsible for what you submit.

## Rights to contributions

> [!IMPORTANT]
> **Draft, not in force.** This text has not been checked by a lawyer. It applies only once the maintainer has approved it
> and removed this note. Until then, no contributions from others are accepted.

By ticking the box in the pull request, you agree for the contribution in that pull request:

- You keep the copyright of your contribution.
- You contribute it under the license of the repository you send it to. The app is licensed under AGPL 3.0 or later, the
  extension kit under MIT.
- You additionally allow the maintainer to use your contribution and license it under other terms, for example in a paid
  edition.
- You confirm that you are allowed to do this, for example that your employer has no rights to the contribution or agrees.

A pull request without the tick is not merged.

## Extensions

Adding a broker: [docs/plugins.md](docs/plugins.md). Every new version of a plugin is checked automatically and then read
and approved by the maintainer ([review](docs/plugins.md#review-and-release)).

## Conduct

Be kind and constructive, see the [Code of Conduct](CODE_OF_CONDUCT.md).
