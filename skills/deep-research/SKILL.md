---
name: deep-research
description: Conduct comprehensive research on a codebase feature or system to create deep understanding through visual documentation. Use when the user wants to understand how something works, research a feature, document a system, or create architecture diagrams.
---

# Deep Research

Conduct comprehensive research on a feature, system, or workflow to create deep human understanding through visual documentation and analysis.

## Core Approach

- **Human Understanding First** - Explain concepts intuitively
- **Visual Heavy** - Create Mermaid diagrams for every major concept
- **Collaborative** - Ask clarifying questions throughout
- **Comprehensive** - Cover architecture, data flow, edge cases, performance, security

## Research Process

### Phase 1: Silent Investigation
Conduct thorough codebase exploration without commentary:
- Read source files, configs, and documentation
- Map file relationships and dependencies
- Identify key components, functions, and data structures

### Phase 2: Collaborative Deep Dive
Ask clarifying questions throughout:
- **Business Context:** "What does this represent in the real world?"
- **User Experience:** "How do users actually interact with this?"
- **Edge Cases:** "What happens when X fails?"
- **Assumptions:** "Is my understanding correct?"

Don't wait until the end - clarify as you go.

### Phase 3: Visual Documentation
Create research document at `.ai/research/{topic_slug}.md`.

Generate topic slug: lowercase, underscores for spaces, no special chars, max 25 chars.

## Document Template

```markdown
# Research: {Topic}

## Overview & Context
Brief explanation of what this covers and why it matters.

### High-Level Architecture
{Mermaid architecture diagram}

### Key Concepts
{Core concepts translated to human-understandable descriptions}

## Data Flow Analysis

### Primary Data Flow
{Mermaid sequence diagram or flowchart}

### Code Path Flow
For each step, document:

🔸 `file_path.ext:line_range` - description
```language
// actual code snippet
```
**Data In:** `{example input}`
**Data Out:** `{example output}`
**Side Effects:**
- 📖 Database reads
- ✍️ Database writes
- 📧 External API calls
- 🔔 Notifications

### Data States & Lifecycle
{Mermaid state diagram}

## Component Deep Dive

### Component Architecture
{Mermaid diagram of internal structure}

### Key Functions
{Purpose, inputs, outputs, side effects}

### Inter-Component Communication
{Mermaid diagram}

## Edge Cases & Quirks

### Error Scenarios
{Flowchart of error paths}

### Known Quirks
{Non-obvious behaviors}

## Performance & Security

### Performance Bottlenecks
{Potential issues}

### Security Considerations
{Vulnerabilities and mitigations}

## Technical Debt

### Code Quality Issues
{Areas needing improvement}

### Architecture Limitations
{Current limitations}

## Summary

### Mental Model
{Simple diagram or analogy}

### Key Takeaways
{3-5 most important insights}
```

## Visual Requirements

**Mandatory diagrams:**
- Architecture overview
- Primary data flow
- File flow (data path through files)
- Component interaction
- Error handling flowchart
- At least one state diagram

**Guidelines:**
- Use `create_diagram` tool to create and test all diagrams
- Test each diagram immediately to ensure it renders
- Prioritize clarity over technical accuracy
- Add explanatory text after each diagram

## Completion Criteria

- All major components documented and diagrammed
- Data flow clearly mapped
- Edge cases identified
- Performance and security analyzed
- Document allows understanding without reading code
