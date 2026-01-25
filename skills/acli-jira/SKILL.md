---
name: acli-jira
description: Work with Jira tickets using Atlassian CLI (acli). Use when the user wants to search, view, transition, assign, or manage Jira work items from the command line. Handles ticket status changes, searching with JQL, viewing ticket details, and common ticket management workflows.
---

# Using acli for Jira

## Quick Reference

**Main command structure:**
```bash
acli jira workitem [command] [options]
```

**Common commands:**
- `search` - Find tickets using JQL queries
- `view` - View ticket details
- `transition` - Move tickets between statuses
- `assign` - Assign tickets to users
- `edit` - Edit ticket fields

## Searching Tickets

Use JQL (Jira Query Language) to search for tickets:

```bash
# Search by status
acli jira workitem search --jql 'status = "Ready"' --fields "key,summary,status" --limit 10

# Search assigned to current user
acli jira workitem search --jql 'assignee = currentUser() ORDER BY updated DESC' --fields "key,summary,status" --limit 10

# Search with multiple fields
acli jira workitem search --jql 'project = ENG AND status = "In Progress"' --fields "key,summary,status,assignee" --limit 50
```

**Common JQL patterns:**
- `status = "Status Name"` - Exact status match
- `assignee = currentUser()` - Current user's tickets
- `project = PROJECT_KEY` - Filter by project
- `ORDER BY updated DESC` - Sort by update time

**Output formats:**
- Default: Table format
- `--json` - JSON output
- `--csv` - CSV output
- `--web` - Open in browser

## Viewing Tickets

View ticket details:

```bash
# View single ticket
acli jira workitem view ENG-2122

# View with specific fields
acli jira workitem view ENG-2122 --fields "key,summary,status,assignee,description"

# View in JSON format
acli jira workitem view ENG-2122 --json

# View in browser
acli jira workitem view ENG-2122 --web
```

## Transitioning Tickets

Move tickets between statuses:

```bash
# Transition by ticket key
acli jira workitem transition --key "ENG-2122" --status "In Progress" --yes

# Transition multiple tickets
acli jira workitem transition --key "ENG-2122,ENG-2123" --status "Done" --yes

# Transition using JQL query
acli jira workitem transition --jql 'status = "Ready"' --status "In Progress" --yes
```

**Important notes:**
- Status names may include prefixes (e.g., "3 - READY", "4 - IN PROGRESS")
- Use `--yes` flag to skip confirmation prompts
- If transition fails, check available transitions with `view` command
- Status names are case-sensitive

## Common Workflows

### Moving Ready Tickets to In Progress

```bash
# 1. Find tickets in Ready status
acli jira workitem search --jql 'status = "Ready" OR status = "3 - READY"' --fields "key,summary,status"

# 2. Transition to In Progress
acli jira workitem transition --key "TICKET-KEY" --status "In Progress" --yes
# Or try: --status "4 - IN PROGRESS" if the above doesn't work
```

### Finding and Assigning Tickets

```bash
# Find unassigned tickets
acli jira workitem search --jql 'assignee is EMPTY AND status != Done' --fields "key,summary,status"

# Assign ticket
acli jira workitem assign --key "ENG-2122" --assignee "username"
```

### Bulk Operations

```bash
# Transition multiple tickets matching criteria
acli jira workitem transition --jql 'project = ENG AND status = "Ready"' --status "In Progress" --yes

# View multiple tickets
acli jira workitem view ENG-2122 ENG-2123 ENG-2124 --fields "key,summary,status"
```

## Status Format Patterns

Status names in Jira may follow different formats:
- Simple: `"Ready"`, `"In Progress"`, `"Done"`
- Numbered: `"3 - READY"`, `"4 - IN PROGRESS"`, `"8 - Done"`
- Custom: Project-specific status names

**When transitioning fails:**
1. View the ticket to see current status format: `acli jira workitem view KEY`
2. Try variations of the status name (with/without numbers, different casing)
3. Check available transitions in the ticket view output

## Authentication

Ensure you're authenticated before using acli:

```bash
# Authenticate
acli jira auth

# Check authentication status
acli config show
```

## Error Handling

**Common errors and solutions:**

- `No allowed transitions found`: Status name doesn't match or transition isn't allowed. Check ticket view for exact status name.
- `unknown flag`: Check command syntax with `--help`
- `failed to parse JQL query`: Verify JQL syntax, check field names and operators
- Empty search results: Verify JQL query matches actual data, check status names

## Tips

- Use `--yes` flag for non-interactive operations
- Combine `search` with `transition` for bulk operations
- Use `--json` output for programmatic processing
- Status names are often project-specific - verify exact names before transitioning
- Use `--limit` to control result size in searches
