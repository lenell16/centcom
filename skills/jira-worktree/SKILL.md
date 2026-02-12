---
name: jira-worktree
description: Create a new git worktree branch from a Jira ticket with automatic shared file linking. Use when the user wants to start work on a Jira ticket, create a worktree from a ticket, or set up a new branch for a Jira issue.
---

# Jira Worktree

Create a new DS9 worktree branch from a Jira ticket with automatic shared file linking.

## Related Skills

- **acli-jira** (`/Users/alonzothomas/Developer/tribble/ds9/main/.agents/skills/acli-jira/SKILL.md`) - For general Jira operations, JQL syntax, and `acli` command reference. Consult this skill for troubleshooting Jira queries or authentication issues.

## Bundled Scripts

- **npm script: `worktree-setup`** - Uses the repo-level script at `/Users/alonzothomas/Developer/tribble/ds9/main/scripts/worktree-setup.sh` to copy shared development files and run setup.

## How to use

- Ask the assistant to create a worktree from a Jira ticket
- The assistant will fetch your assigned Jira tickets and let you pick one
- You can also provide a specific ticket key (e.g., `ENG-1234`) or URL

## What this does

1. Fetch your assigned Jira tickets via `acli`
2. Display them in a numbered list with ticket key, summary, and status
3. Wait for you to select a ticket (by number or key)
4. Fetch the selected ticket details and generate a branch name
5. Update the main branch to ensure it's current
6. Create a new branch and worktree in the DS9 folder structure using git
7. Run the shared `worktree-setup` npm script to copy shared development files
8. Open the new worktree in Cursor

## Steps the assistant should execute

### 1) Fetch Assigned Tickets
```bash
acli jira workitem search --jql "assignee = currentUser() AND statusCategory != Done" --fields "key,summary,status" --json
```
See `acli-jira` skill for JQL variations and output format options.

### 2) Display Ticket Selection Menu
Use `AskQuestion` to present tickets as a clickable selection. Each option's `id` should be the ticket key, and `label` should be `KEY - Summary (Status)`.

### 3) Fetch Selected Ticket Details
```bash
acli jira workitem search --jql "key = TICKET_KEY" --fields "key,summary,description,status,priority" --limit 1 --json
```

### 4) Generate Branch Name
Create a hyphenated, lowercase slug from the summary (max ~40 chars). Build branch name as `TICKET_KEY-short-slug`.

### 5) Update Main Branch
```bash
cd /Users/alonzothomas/Developer/tribble/ds9/main
git checkout main --quiet || true
git fetch --all --prune --quiet || true
git pull --quiet || true
```

### 6) Create Branch and Worktree
```bash
cd /Users/alonzothomas/Developer/tribble/ds9/main
git worktree add -b BRANCH_NAME ../BRANCH_NAME main
```
Creates both the branch and worktree at `/Users/alonzothomas/Developer/tribble/ds9/BRANCH_NAME`.

### 7) Run Worktree Setup Script
Run the shared npm script from repo root:
```bash
cd /Users/alonzothomas/Developer/tribble/ds9/main
npm run worktree-setup -- /Users/alonzothomas/Developer/tribble/ds9/main /Users/alonzothomas/Developer/tribble/ds9/BRANCH_NAME
```

### 8) Open in Cursor
```bash
open -a "Cursor" /Users/alonzothomas/Developer/tribble/ds9/BRANCH_NAME
```

## Error Handling

- **Jira issues** (no tickets, auth errors, JQL failures) - See `acli-jira` skill for troubleshooting
- **Git failures** - Check network, permissions, or if worktree already exists
- **Worktree setup fails** - Verify source/destination paths exist
- **Cursor not available** - Fall back to `code` or manual open

## Examples

```
"Create a worktree for my Jira ticket"
# Shows menu of assigned tickets, user selects one

"Create a worktree for ENG-4321"
# Directly processes ENG-4321 ticket

"Set up a branch for https://jira.company.com/browse/ENG-9877"
# Directly processes ENG-9877 ticket from URL
```
