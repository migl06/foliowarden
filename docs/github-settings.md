# Settings of the public repository

What has to be set on GitHub once. The files in the repository do not do this by themselves. Run the commands as the owner,
after the first push of `main`, with `gh` logged in. Then set:

```bash
REPO=migl06/foliowarden
```

## Description, homepage and topics

What GitHub search and search engines show for the repository. At most 20 topics, lower case with hyphens.

```bash
gh repo edit $REPO \
  --description "Local portfolio tracker for stocks and ETFs with limits for AI agents: MCP read access and paper trading. Linux and Android." \
  --homepage "https://migl06.github.io/foliowarden/" \
  --add-topic portfolio-tracker,portfolio-management,stocks,etf,investment-tracker,dividends,personal-finance,finance \
  --add-topic self-hosted,local-first,privacy,mcp,mcp-server,model-context-protocol,ai-agents,paper-trading \
  --add-topic linux,android,fastapi,react
```

Once a `LICENSE` is in the repository, say "open-source" in the description, the READMEs and the project page.

## Project page

The page in `site/` goes online only when you start the workflow. Before the first start, let GitHub Pages take it from Actions:

```bash
gh api -X POST repos/$REPO/pages -f build_type=workflow
gh workflow run pages.yml -R $REPO
```

The preview picture of links to the repository itself is set by hand: Settings → General → Social preview, upload
`site/img/preview.png`.

## Labels

```bash
gh label create "difficulty: 1" -R $REPO --force -c c2e0c6 -d "Mechanical, any agent"
gh label create "difficulty: 2" -R $REPO --force -c bfdadc -d "Small and clearly specified, any agent"
gh label create "difficulty: 3" -R $REPO --force -c fef2c0 -d "Medium, mid-tier model or stronger"
gh label create "difficulty: 4" -R $REPO --force -c f9d0c4 -d "Hard: money, encryption, permissions, user data"
gh label create "difficulty: 5" -R $REPO --force -c e99695 -d "Open question, direction confirmed by the maintainer first"
gh label create "needs-human" -R $REPO --force -c d93f0b -d "The rest needs a person"
gh label create "bug" -R $REPO --force -c d73a4a -d "Something does not work"
gh label create "enhancement" -R $REPO --force -c a2eeef -d "Feature or task"
gh label create "broker" -R $REPO --force -c 5319e7 -d "Support for a broker or bank"
gh label create "accessibility" -R $REPO --force -c 0e8a16 -d "Accessibility barrier"
```

## Merging and discussions

Only squash merges, with the pull request title as commit message and an empty body, so no trailer slips in.

```bash
gh repo edit $REPO --enable-squash-merge --enable-merge-commit=false --enable-rebase-merge=false \
  --enable-auto-merge --delete-branch-on-merge --allow-update-branch --enable-discussions
gh api -X PATCH repos/$REPO -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=BLANK
```

## Protection of `main`

Every change goes through a pull request with a green `all checks passed`, for administrators too. The number of required
approvals is 0: **the maintainer needs no approval** (nobody can approve their own pull request). **Others do need the
maintainer:** a fork has no write access, so only the maintainer can merge it, and `CODEOWNERS` asks for the review.

The check must have run once before GitHub knows its name.

```bash
gh api -X PUT repos/$REPO/branches/main/protection --input - <<'JSON'
{
  "required_status_checks": {"strict": true, "checks": [{"context": "all checks passed"}]},
  "enforce_admins": true,
  "required_pull_request_reviews": {"required_approving_review_count": 0},
  "required_conversation_resolution": true,
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON
```

If you give a second person write access, they could merge without your approval. Then set
`required_approving_review_count` to 1 and `require_code_owner_reviews` to true, and merge your own pull requests by another
way you choose then.

## Security

```bash
gh api -X PUT repos/$REPO/private-vulnerability-reporting
gh api -X PUT repos/$REPO/vulnerability-alerts
gh api -X PATCH repos/$REPO --input - <<'JSON'
{"security_and_analysis": {"secret_scanning": {"status": "enabled"}, "secret_scanning_push_protection": {"status": "enabled"}}}
JSON
```

## Actions

Read-only token, workflows cannot approve pull requests, and the runs of every outside contributor wait for your approval.

```bash
gh api -X PUT repos/$REPO/actions/permissions/workflow -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false
gh api -X PUT repos/$REPO/actions/permissions/fork-pr-contributor-approval -f approval_policy=all_external_contributors
```

## Check

```bash
gh api repos/$REPO/branches/main/protection
gh label list -R $REPO
```

Then open a test pull request and see that all four jobs run and that the merge button stays closed until they are green.

Nothing publishes by itself: there is no release workflow, and `pages.yml` runs only when started by hand.
