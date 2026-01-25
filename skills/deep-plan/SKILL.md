---
name: deep-plan
description: Create comprehensive implementation plans through methodical codebase investigation and collaborative questioning. Use when the user wants to plan a feature, design an implementation approach, or needs architectural guidance before coding.
---

# Deep Plan

Create comprehensive implementation plans through thorough investigation and collaborative questioning. Works with Cursor's Plan Mode.

## Modes

This skill supports two operational modes:

### Guided Flow
For structured planning with explicit checkpoints. Follow the three phases in order, stopping at each checkpoint.

### Natural Flow
For fluid planning where Plan Mode handles the pacing. Use the methodology below but let the conversation flow naturally.

---

## Phase 1: Investigation

Use Task subagents with `subagent_type="explore"` for parallel codebase exploration. This is faster and more thorough than manual commands.

**Launch multiple explore subagents simultaneously:**
```
"How does [feature area] work in this codebase?"
"What patterns are used for [relevant concern]?"
"Where are the [components] defined and how do they interact?"
"What existing code could be reused or extended?"
```

**Investigation goals:**
- Understand existing architecture and patterns
- Identify files that will need modification
- Find related functionality to integrate with
- Discover constraints and conventions

**Guided Flow:** Complete investigation silently, then proceed to Phase 2.
**Natural Flow:** Share key findings as you discover them.

---

## Phase 2: Questions

Ask clarifying questions to ensure the plan addresses real requirements. Use `AskQuestion` tool for structured multi-choice questions when appropriate.

### Question Categories

**Scope and Requirements:**
- Edge cases to handle?
- Integration with existing systems?
- Performance or scale considerations?

**Technical Approach:**
- Follow existing patterns or introduce new ones?
- Modify existing components or create new?
- Preference between viable approaches?

**Integration and Dependencies:**
- Work with discovered related functionality?
- Use existing utilities or create new?
- How should this interact with [discovered system]?

**User Experience:**
- Behavior in specific scenarios?
- Error handling and feedback?
- Existing UI patterns to follow?

**Priority and Constraints:**
- Critical vs nice-to-have parts?
- Systems to avoid modifying?
- Incremental delivery preferred?

### Presenting Questions

- Group related questions under clear headings
- Provide context for why you're asking
- Offer options when multiple approaches are viable
- Reference specific code/files discovered

**Guided Flow:** STOP here. Wait for user answers before proceeding to Phase 3.
**Natural Flow:** Ask questions as they arise, confirm understanding before planning.

---

## Phase 3: Plan Output

Use `CreatePlan` tool to output the implementation plan. Cursor tracks the plan natively and transitions to implementation.

### Plan Structure

**Overview:** Single paragraph explaining goal and approach

**Todos:** Specific, actionable implementation steps including:
- Files to create or modify (with paths)
- Functions/classes to add or change
- Dependencies to add
- Tests to write
- Order of implementation

### Quality Standards

- Cite specific file paths
- Be comprehensive - another developer could execute without additional investigation
- Consider edge cases and error handling
- Note any risks or areas needing extra attention

---

## Quick Reference

| Phase | Guided Flow | Natural Flow |
|-------|-------------|--------------|
| Investigation | Silent, then report | Share findings as discovered |
| Questions | Explicit stop, wait for answers | Ask as needed, flowing |
| Plan Output | After answers received | When understanding is complete |

**Tools:**
- `Task` with `subagent_type="explore"` for investigation
- `AskQuestion` for structured clarification
- `CreatePlan` for plan output
