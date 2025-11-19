# /pr-worktree

Create a new DS9 worktree branch from an open GitHub pull request with automatic shared file linking.

## How to use

- Invoke: `/pr-worktree` (no parameters needed)
- The assistant will fetch open PRs from tribble/ds9 (excluding sunil-tribble's PRs) and let you pick one
- You can also provide a specific PR: `/pr-worktree 123` or `/pr-worktree https://github.com/tribble/ds9/pull/456`

## What this does

1. Fetch open pull requests from tribble/ds9 repository using `gh` CLI
2. Filter out PRs authored by sunil-tribble using jq
3. Display them in a numbered list with PR number, title, author, and status
4. Wait for you to select a PR (by number or PR number)
5. Fetch the selected PR details to get the source branch name
6. Update the main branch to ensure it's current
7. Create a new worktree for the PR's source branch in the DS9 folder structure
8. Run the link-shared-files.sh script to copy shared development files
9. Open the new worktree in Cursor

## Steps the assistant should execute

### 1) Fetch Open PRs
Use `gh` CLI to get open PRs from tribble/ds9:
```bash
gh pr list --repo tribble/ds9 --state open --json number,title,headRefName,author,state --jq '[.[] | select(.author.login != "sunil-tribble")]'
```
- Returns JSON array of PRs excluding sunil-tribble's PRs
- Includes PR number, title, source branch name, author, and state
- The `headRefName` field contains the source branch name needed for worktree creation

### 2) Display PR Selection Menu
Present PRs in a numbered list format:
```
Your available pull requests:

1. PR #123 - Fix authentication bug in login flow (by john-doe) [Open]
2. PR #456 - Add user permissions system (by jane-smith) [Open]
3. PR #789 - Implement new feature X (by alice-wilson) [Open]

Please select a PR by number (1-3) or by PR number (#123):
```

### 3) Process Selection
Wait for user input and:
- If number provided: Use the corresponding PR from the list
- If PR number provided: Fetch that specific PR details
- If invalid: Ask for clarification

### 4) Fetch Selected PR Details
Use `gh` CLI to get the full PR information:
```bash
gh pr view PR_NUMBER --repo tribble/ds9 --json headRefName,title,author
```
- Get source branch name, title, and author details
- The `headRefName` field contains the branch name to checkout

### 5) Update Main Branch
Ensure main branch is up-to-date using terminal commands:
```bash
cd /Users/alonzothomas/Developer/tribble/ds9/main
git fetch --all --prune --quiet || true
git pull --quiet || true
echo "Main branch updated"
```

### 6) Create Worktree
Use standard git commands to create a new worktree:
```bash
cd /Users/alonzothomas/Developer/tribble/ds9/main
git worktree add ../SOURCE_BRANCH_NAME SOURCE_BRANCH_NAME
```
- Creates both the worktree directory and checks out the PR's source branch
- Path will be `/Users/alonzothomas/Developer/tribble/ds9/SOURCE_BRANCH_NAME`

### 7) Run Link Shared Files Script
Copy shared development files from main to the new worktree (includes node_modules for faster setup):
```bash
bash /Users/alonzothomas/Developer/personal/centcom-ts/src/scripts/link-shared-files.sh /Users/alonzothomas/Developer/tribble/ds9/main /Users/alonzothomas/Developer/tribble/ds9/SOURCE_BRANCH_NAME
```

### 8) Open in Cursor
Open the new worktree in Cursor:
```bash
open -a "Cursor" /Users/alonzothomas/Developer/tribble/ds9/SOURCE_BRANCH_NAME
```

## Error Handling

Handle these error cases gracefully:
- No open PRs found (excluding sunil-tribble)
- Invalid selection (number out of range, invalid PR number)
- PR not found
- Git operations fail (network issues, permissions)
- Worktree directory already exists
- Link script fails
- Cursor not available
- Branch name contains invalid characters for filesystem

For each error, provide clear feedback and suggest next steps.

## Examples

```bash
/pr-worktree
# Shows menu of open PRs, user selects one

/pr-worktree 123
# Directly processes PR #123

/pr-worktree https://github.com/tribble/ds9/pull/456
# Directly processes PR #456 from URL
```

## Branch Name Handling

Since PR source branches may contain slashes (e.g., `feature/auth/login`), sanitize branch names for filesystem compatibility:
- Replace `/` with `-` in directory names
- Example: `feature/auth/login` becomes `feature-auth-login` directory
- The actual git branch name remains unchanged
