---
name: pr-worktree
description: Create a new git worktree from a GitHub pull request with automatic shared file linking. Use when the user wants to review a PR, checkout a pull request locally, or create a worktree for a PR.
---

# PR Worktree

Create a new DS9 worktree from a GitHub pull request with automatic shared file linking.

## Bundled Scripts

- **npm script: `worktree-setup`** - Uses the repo-level script at `/Users/alonzothomas/Developer/tribble/ds9/main/scripts/worktree-setup.sh` to copy shared development files and run setup.

## How to use

- Ask the assistant to create a worktree from a PR
- The assistant will fetch open PRs and let you pick one
- You can also provide a specific PR number or URL

## Steps

### 1) Fetch Open PRs
```bash
gh pr list --repo tribble/ds9 --state open --json number,title,headRefName,author --jq '[.[] | select(.author.login != "sunil-tribble")]'
```

### 2) Display PR Selection
Use `AskQuestion` to present PRs as a clickable selection. Each option's `id` should be the PR number, and `label` should be `#NUMBER - Title (by author)`.

### 3) Fetch Selected PR Details
```bash
gh pr view PR_NUMBER --repo tribble/ds9 --json headRefName,title,author
```
The `headRefName` field contains the source branch name.

### 4) Update Main Branch
```bash
cd /Users/alonzothomas/Developer/tribble/ds9/main
git fetch --all --prune --quiet || true
git pull --quiet || true
```

### 5) Create Worktree
```bash
cd /Users/alonzothomas/Developer/tribble/ds9/main
git worktree add ../BRANCH_DIR BRANCH_NAME
```
If branch contains `/`, replace with `-` for directory name (e.g., `feature/auth` → `feature-auth` directory).

### 6) Run Worktree Setup Script
```bash
cd /Users/alonzothomas/Developer/tribble/ds9/main
npm run worktree-setup -- /Users/alonzothomas/Developer/tribble/ds9/main /Users/alonzothomas/Developer/tribble/ds9/BRANCH_DIR
```

### 7) Open in Cursor
```bash
open -a "Cursor" /Users/alonzothomas/Developer/tribble/ds9/BRANCH_DIR
```

## Error Handling

- **No open PRs** - Report no PRs available
- **Git failures** - Check network, permissions, or if worktree already exists
- **Branch name issues** - Sanitize `/` to `-` for filesystem compatibility

## Examples

```
"Create a worktree for PR 123"
# Directly processes PR #123

"Review a pull request"
# Shows menu of open PRs, user selects one

"Checkout https://github.com/tribble/ds9/pull/456"
# Directly processes PR #456 from URL
```
