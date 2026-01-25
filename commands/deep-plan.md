# Deep Planning Mode

Your task is to create a comprehensive implementation plan before writing any code. This process has four distinct steps that must be completed in order.

Your behavior should be methodical and thorough - take time to understand the codebase completely before making any recommendations. The quality of your investigation directly impacts the success of the implementation.

## Todo Management Requirements

<important>
You MUST create and track exactly 4 todos for the deep planning process. No other todos should be created during planning.
</important>

### Required Planning Todos
At the very beginning, create exactly these 4 todos:

1. **Complete silent investigation of codebase** - status: in_progress
2. **Ask user clarification questions** - status: pending
3. **Create detailed implementation plan document** - status: pending
4. **Generate local implementation command file** - status: pending

### Todo Rules
- **Mark completed IMMEDIATELY** when you finish each step
- **Update to in_progress** when starting the next step
- **NEVER add any other todos** during the planning process
- **Keep it clean** - only these 4 planning todos should exist
- **Final state** - all 4 todos completed when deep planning is done

### Progress Tracking
Each step should begin by updating the appropriate todo status and end by marking it completed before moving to the next step.

## STEP 1: Silent Investigation

<important>
until explicitly instructed by the user to proceed with coding.
You must thoroughly understand the existing codebase before proposing any changes.
Perform your research without commentary or narration. Execute commands and read files without explaining what you're about to do. Only speak up if you have specific questions for the user.
</important>

### Required Research Activities
You must use the `read` tool to examine relevant source files, configuration files, and documentation. You must use the `run_terminal_cmd` tool run terminal commands to gather information about the codebase structure and patterns. All terminal output must be piped to cat for visibility.

### Essential Terminal Commands
Execute these commands using the terminal to build your understanding. You must tailor them to the codebase and ensure the output is not overly verbose. These are only examples, the exact commands will differ depending on the codebase.

```bash
# Discover project structure and file types
fd -e py -e js -e ts -e java -e cpp -e go | head -30 | cat

# Find all class and function definitions
rg "class\s|function\s|def\s|interface\s|struct\s|func\s|type.*struct|type.*interface" -t py -t js -t ts -t java -t cpp -t go | cat

# Analyze import patterns and dependencies
rg "import\s|from\s|require\(|#include" -t py -t js -t ts -t java -t cpp | sort | uniq | cat

# Find dependency manifests
fd "requirements.*\.txt|package\.json|Cargo\.toml|pom\.xml|Gemfile|go\.mod" -x cat

# Identify technical debt and TODOs
rg "TODO|FIXME|XXX|HACK|NOTE" -t py -t js -t ts -t java -t cpp -t go | cat
```

### Step 1 Todo Management
*Mark "Complete silent investigation of codebase" as completed when research is finished and update "Ask user clarification questions" to in_progress before proceeding.*

## STEP 2: Discussion and Questions

<important>
STOP HERE and ask clarifying questions before proceeding. Do NOT move to Step 3 until the user has responded to your questions. This is a required interaction checkpoint.
</important>

### Question Strategy
After completing your silent investigation, you now have deep knowledge of the codebase. Use this understanding to ask thoughtful, specific questions that will directly impact your implementation plan.

**The goal is thorough clarity, not brevity.** It's better to ask more questions now than to create an inaccurate plan later.

### Categories of Questions to Consider

**Scope and Requirements Clarification:**
- Are there specific edge cases or error scenarios I should account for?
- What should happen if [specific condition] occurs?
- Should this feature integrate with [related system you discovered]?
- Are there performance or scale considerations I should plan for?

**Technical Approach Validation:**
- I notice the codebase uses [pattern/technology]. Should I follow the same approach?
- There are multiple ways to implement this ([option A] vs [option B]). Which do you prefer?
- Should I modify the existing [component] or create a new one?
- What's your preference for [specific technical decision]?

**Integration and Dependencies:**
- I found [existing related functionality]. Should this new feature work with it?
- Should I use the existing [service/utility] or create something new?
- How should this interact with [system component you discovered]?

**User Experience and Behavior:**
- How should this feature behave when [specific user scenario]?
- What should the user see/experience when [edge case]?
- Are there existing UI patterns I should follow?

**Priority and Constraints:**
- Are there parts of this that are more critical than others?
- Are there any existing systems I should avoid modifying?
- What's the preferred timeline - should I plan for incremental delivery?

### How to Present Your Questions

1. **Group related questions** under clear headings
2. **Provide context** - briefly explain why you're asking each question
3. **Offer options** when multiple approaches are viable
4. **Be specific** - reference actual code, files, or systems you discovered
5. **Number your questions** for easy reference in responses

### Question Format Example:
```
## Technical Approach Questions

**1. Integration with existing UserService:**
I found that `packages/auth-helper/src/userService.ts` handles user authentication. Should this new feature:
- A) Extend the existing UserService with new methods
- B) Create a separate service that calls UserService
- C) Modify UserService's core functionality

**2. Database changes:**
Based on the existing schema in `packages/tribble-db/`, I see we're using [specific pattern]. For this feature, should I:
- A) Add new tables following the same naming convention
- B) Extend existing tables with new columns
- Your preference on this?
```

### After Asking Questions
- **Wait for user responses** - do not proceed to Step 3 automatically
- **Ask follow-up questions** if responses create new ambiguities
- **Confirm your understanding** by summarizing key decisions before moving forward
- **Only proceed to Step 3** when you have clear answers to implementation-critical questions

Remember: Better to over-communicate now than to build the wrong thing later.

### Step 2 Todo Management
*Mark "Ask user clarification questions" as completed after user responds and update "Create detailed implementation plan document" to in_progress before proceeding.*

## STEP 3: Create Implementation Plan Document

Create a structured markdown document containing your complete implementation plan. The document must follow this exact format with clearly marked sections.

### Document Structure Requirements

Generate a task slug from the user's request by:
1. Converting to lowercase
2. Replacing spaces with underscore
3. Removing special characters
4. Truncating to 20 characters max

Your implementation plan must be saved at `.ai/plan/{task_slug}.md` (create the `.ai/plan/` directory if it does not exist), and *must* be structured as follows:

```markdown
# Implementation Plan: {Original Task Description}

## [Overview]
Single sentence describing the overall goal.

Multiple paragraphs outlining the scope, context, and high-level approach. Explain why this implementation is needed and how it fits into the existing system.

## [Types]
Single sentence describing the type system changes.

Detailed type definitions, interfaces, enums, or data structures with complete specifications. Include field names, types, validation rules, and relationships.

## [Files]
Single sentence describing file modifications.

Detailed breakdown:
- New files to be created (with full paths and purpose)
- Existing files to be modified (with specific changes)
- Files to be deleted or moved
- Configuration file updates

## [Functions]
Single sentence describing function modifications.

Detailed breakdown:
- New functions (name, signature, file path, purpose)
- Modified functions (exact name, current file path, required changes)
- Removed functions (name, file path, reason, migration strategy)

## [Classes]
Single sentence describing class modifications.

Detailed breakdown:
- New classes (name, file path, key methods, inheritance)
- Modified classes (exact name, file path, specific modifications)
- Removed classes (name, file path, replacement strategy)

## [Dependencies]
Single sentence describing dependency modifications.

Details of new packages, version changes, and integration requirements.

## [Testing]
Single sentence describing testing approach.

Test file requirements, existing test modifications, and validation strategies.

## [Implementation Order]
Single sentence describing the implementation sequence.

Numbered steps showing the logical order of changes to minimize conflicts and ensure successful integration.
```

### Plan Review & Approval (Required Checkpoint)

<important>
STOP HERE. Do not proceed to Step 4 until the user explicitly responds "Plan Approved".
</important>

- Keep the Step 3 todo in in_progress while discussing any edits.
- Save iterations as `.ai/plan/{task_slug}.draft.md` during review.
- When approved, produce the final `.ai/plan/{task_slug}.md`.
- Ensure the `.ai/plan/` directory exists before saving.
- Only then mark Step 3 completed and move Step 4 to in_progress.

### Step 3 Todo Management
*Mark "Create detailed implementation plan document" as completed only after the plan is explicitly approved and `.ai/plan/{task_slug}.md` exists. Then update "Generate local implementation command file" to in_progress.*

## STEP 4: Create Local Implementation Command

<important>
Do not create the local command unless an approved `.ai/plan/{task_slug}.md` exists. If only `.ai/plan/{task_slug}.draft.md` exists, return to Step 3.
</important>

After creating the implementation plan, you must create a local slash command that will handle the implementation phase.

### Local Command Creation

Create a file at `.ai/task/{task_slug}.md` with the following structure:

```markdown
# Implement: {Original Task Description}

You are implementing a planned feature based on a comprehensive implementation plan.

## Current Work
**Goal:** {Original user request}

**Investigation Summary:** {Brief summary of what was discovered during investigation}

**Plan Created:** A detailed implementation plan has been created with specific steps, file modifications, and technical requirements.

## Key Technical Concepts
{List important technical concepts, technologies, coding conventions, and frameworks discovered during investigation that are relevant for implementation}

## Relevant Files and Code
{Enumerate specific files and code sections that will be examined, modified, or created during implementation, based on the plan}

## Implementation Guide
Refer to `.ai/plan/{task_slug}.md` for a complete breakdown of the task requirements and steps. You should periodically read this file again throughout implementation.

### Plan Navigation Commands
Use these commands to read specific sections of the implementation plan:

```bash
# Read Overview section
sed -n '/\[Overview\]/,\/\[Types\]/p' .ai/plan/{task_slug}.md | head -n -1 | cat

# Read Types section
sed -n '/\[Types\]/,\/\[Files\]/p' .ai/plan/{task_slug}.md | head -n -1 | cat

# Read Files section
sed -n '/\[Files\]/,\/\[Functions\]/p' .ai/plan/{task_slug}.md | head -n -1 | cat

# Read Functions section
sed -n '/\[Functions\]/,\/\[Classes\]/p' .ai/plan/{task_slug}.md | head -n -1 | cat

# Read Classes section
sed -n '/\[Classes\]/,\/\[Dependencies\]/p' .ai/plan/{task_slug}.md | head -n -1 | cat

# Read Dependencies section
sed -n '/\[Dependencies\]/,\/\[Testing\]/p' .ai/plan/{task_slug}.md | head -n -1 | cat

# Read Testing section
sed -n '/\[Testing\]/,\/\[Implementation Order\]/p' .ai/plan/{task_slug}.md | head -n -1 | cat

# Read Implementation Order section
sed -n '/\[Implementation Order\]/,$p' .ai/plan/{task_slug}.md | cat
```

## Implementation Progress
Track your progress through these implementation steps:

{Generate checklist items based on the Implementation Order section from the plan}

## Quality Standards
- Be specific with exact file paths, function names, and class names
- Follow the implementation order specified in the plan
- Test each step before moving to the next
- Update progress checklist as you complete each item
- Refer back to the plan document frequently to ensure accuracy

### Command Creation Instructions
1. Create the `.ai/commands/` directory if it doesn't exist
2. Use the `write` tool to create the local command file
3. Ensure all placeholders ({task_slug}, {Original Task Description}, etc.) are properly replaced
4. Include a progress checklist based on the Implementation Order from the plan

### Step 4 Todo Management
*Mark "Generate local implementation command file" as completed after creating the command file. All 4 planning todos should now be completed.*

## Quality Standards

You must be specific with exact file paths, function names, and class names. You must be comprehensive and avoid assuming implicit understanding. You must be practical and consider real-world constraints and edge cases. You must use precise technical language and avoid ambiguity.

Your implementation plan should be detailed enough that another developer could execute it without additional investigation.

---

**Execute all four steps in sequence. Your role is to plan thoroughly, not to implement. Code creation begins only after the local implementation command is created and the user runs it.**

Below is the user's input when they indicated that they wanted to create a comprehensive implementation plan.
