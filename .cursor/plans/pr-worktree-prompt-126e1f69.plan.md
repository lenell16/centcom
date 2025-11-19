<!-- 126e1f69-f66d-482a-ba6e-47fd51563940 c2da47b4-eb6d-489c-a684-72b365a4eeb2 -->
# Create PR Worktree Prompt

## Files to Create

### 1. `src/commands/pr-worktree.md`

Create a new command documentation file following the pattern from `jira-worktree.md`:

**Key differences from jira-worktree:**

- Use `gh` CLI to fetch and filter PRs instead of MCP tools
- Filter out PRs authored by "sunil-tribble" using jq
- Display PR number, title, author, and status
- Use PR source branch name directly (no slug generation needed)
- Use standard git commands for worktree creation
- Include PR URL in the display for easy reference

**Structure:**

- Command description and usage
- Step-by-step execution guide:

  1. Fetch open PRs from GitHub (tribble/ds9 repo)
  2. Filter out PRs by sunil-tribble
  3. Display selection menu with PR #, title, author, status
  4. Process user selection (by number or PR #)
  5. Fetch PR details to get source branch name
  6. Update main branch (`/Users/alonzothomas/Developer/tribble/ds9/main`)
  7. Create worktree using GitKraken MCP for the PR's source branch
  8. Run link-shared-files.sh script
  9. Open in Cursor

- Error handling section
- Examples

### 2. `src/prompts/pr-worktree.ts`

Create the prompt handler file following the pattern from `jira-worktree.ts`:

```typescript
import { z } from "zod";
import { InferSchema, type PromptMetadata } from "xmcp";
import { readCommandFile } from "../utils/command-reader";

export const schema = {};

export const metadata: PromptMetadata = {
  name: "pr_worktree",
  title: "PR Worktree Creator",
  description: "Create a new DS9 worktree for an open GitHub pull request.",
  role: "user",
};

export default function promptHandler({ }: InferSchema<typeof schema>) {
  return readCommandFile("pr-worktree.md");
}
```

## Implementation Details

**PR Fetching:**

- Use `gh` CLI to fetch PRs with proper filtering
- Command: `gh pr list --repo tribble/ds9 --state open --json number,title,headRefName,author,state --jq '[.[] | select(.author.login != "sunil-tribble")]'`
- This returns JSON array of PRs excluding sunil-tribble's PRs
- Parse JSON to display selection menu
- The `headRefName` field contains the source branch name needed for worktree creation

**Worktree Path:**

- Use source branch name from PR (e.g., `feature/add-auth`)
- Path: `/Users/alonzothomas/Developer/tribble/ds9/{source_branch_name}`
- Handle branch names with slashes by sanitizing for directory names

**Display Format:**

```
Your available pull requests:

1. PR #123 - Fix authentication bug (by john-doe) [Open]
2. PR #456 - Add user permissions (by jane-smith) [In Review]

Please select a PR by number (1-2) or by PR number (#123):
```

This approach provides detailed explanations because:

- The PR worktree workflow differs from Jira tickets in how branches are named (using existing PR branch vs. generating new slugs)
- Filtering logic is new and needs to be explicit
- Repository parameters are required for GitKraken MCP tools
- Branch name sanitization may be needed for filesystem compatibility

### To-dos

- [ ] Create src/commands/pr-worktree.md with PR fetching, filtering, and worktree creation steps
- [ ] Create src/prompts/pr-worktree.ts prompt handler