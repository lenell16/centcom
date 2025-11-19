# /jira-worktree

Create a new DS9 worktree branch from a Jira ticket with automatic shared file linking.

## How to use

- Invoke: `/jira-worktree` (no parameters needed)
- The assistant will fetch your assigned Jira tickets and let you pick one
- You can also provide a specific ticket: `/jira-worktree ENG-1234` or `/jira-worktree https://jira.company.com/browse/ENG-9877`

## What this does

1. Fetch your assigned Jira tickets via Atlassian MCP tools
2. Display them in a numbered list with ticket key, summary, and status
3. Wait for you to select a ticket (by number or key)
4. Fetch the selected ticket details and generate a branch name
5. Update the main branch to ensure it's current
6. Create a new branch and worktree in the DS9 folder structure
7. Run the link-shared-files.sh script to copy shared development files
8. Open the new worktree in Cursor

## Steps the assistant should execute

### 1) Fetch Assigned Tickets
Use GitKraken MCP tools to get tickets assigned to you:
- Use `mcp_GitKraken_issues_assigned_to_me` to fetch assigned issues
- Retrieve list of tickets with key, summary, and status

### 2) Display Ticket Selection Menu
Present tickets in a numbered list format:
```
Your assigned Jira tickets:

1. ENG-1234 - Fix authentication bug in login flow (In Progress)
2. ENG-9877 - Add user permissions system (To Do)
3. PROJ-1001 - Implement new feature X (To Do)
4. BUG-5555 - Critical error in payment processing (High Priority)

Please select a ticket by number (1-4) or by key (ENG-1234):
```

### 3) Process Selection
Wait for user input and:
- If number provided: Use the corresponding ticket from the list
- If key provided: Fetch that specific ticket details
- If invalid: Ask for clarification

### 4) Fetch Selected Ticket Details
Use GitKraken MCP tools to get the full ticket information:
- Use `mcp_GitKraken_issues_get_detail` to fetch complete ticket details
- Get summary, description, status, priority, and other relevant details

### 5) Generate Branch Name
Create a hyphenated, lowercase slug from the summary (max ~40 chars). Build branch name as `TICKET_KEY-short-slug`.

### 6) Update Main Branch
Ensure main branch is up-to-date using terminal commands:
```bash
cd /Users/alonzothomas/Developer/tribble/ds9/main
git fetch --all --prune --quiet || true
git pull --quiet || true
echo "Main branch updated"
```

### 7) Create Branch and Worktree
Use GitKraken MCP tools to create a new worktree:
- Use `mcp_GitKraken_git_worktree` with action "add" to create new worktree
- Set path to `/Users/alonzothomas/Developer/tribble/ds9/BRANCH_NAME`
- Set branch to the generated branch name
- This will create both the branch and worktree in one operation

### 8) Run Link Shared Files Script
Copy shared development files from main to the new worktree (includes node_modules for faster setup):
```bash
bash /Users/alonzothomas/Developer/personal/centcom-ts/src/scripts/link-shared-files.sh /Users/alonzothomas/Developer/tribble/ds9/main /Users/alonzothomas/Developer/tribble/ds9/BRANCH_NAME
```

### 9) Open in Cursor
Open the new worktree in Cursor:
```bash
open -a "Cursor" /Users/alonzothomas/Developer/tribble/ds9/BRANCH_NAME
```

## Error Handling

Handle these error cases gracefully:
- No assigned tickets found
- Invalid selection (number out of range, invalid key)
- Jira ticket not found
- Git operations fail (network issues, permissions)
- Worktree directory already exists
- Link script fails
- Cursor not available

For each error, provide clear feedback and suggest next steps.

## Examples

```bash
/jira-worktree
# Shows menu of assigned tickets, user selects one

/jira-worktree ENG-4321
# Directly processes ENG-4321 ticket

/jira-worktree https://jira.company.com/browse/ENG-9877
# Directly processes ENG-9877 ticket from URL
```
