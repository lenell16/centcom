---
name: eng-pr-ready-slack
description: Drafts a Slack message announcing an ENG PR is ready for review. Use when the user asks for a PR ready message, Slack announcement for a PR, or to share a PR with the team. Outputs the message in a code snippet with Slack-compatible formatting.
---

# ENG PR Ready for Review – Slack Message

## Instructions

When the user asks for a PR-ready Slack message or similar:

1. Get the ticket key (e.g., ENG-2451) and PR URL. Use `gh pr view --json url,number` or ask if needed.
2. Output the message inside a markdown code snippet.
3. Use Slack formatting: `*text*` for bold. Do not include a summary—Slack will show link previews.

## Template

```
*[TICKET] PR ready for review*

[PR_URL]
```

Example:
```
*ENG-2451 PR ready for review*

https://github.com/tribble-ai/ds9/pull/3929
```

## Output Format

Always wrap the final message in a markdown code block so the user can copy it:

```md
*ENG-XXXX PR ready for review*

https://github.com/org/repo/pull/NNNN
```
