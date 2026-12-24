---
name: code-review
description: Review pull requests, diffs, and uncommitted changes. Validates code against the project's actual conventions by reading sibling files, not against hardcoded rules.
---

# Code Review Skill

Review code changes systematically, providing structured feedback. Convention
findings MUST be backed by evidence from sibling files in the same codebase —
never by hardcoded rules.

## When to Use

- Reviewing pull requests
- Reviewing staged/unstaged changes
- Before committing code
- When user asks for feedback on code

## Review Process

### 1. Gather Context

```bash
# For uncommitted changes
git diff
git diff --staged

# For a PR
gh pr view [number] --json additions,deletions,files
gh pr diff [number]
```

### 2. Learn Project Conventions (MANDATORY — every diff, no exceptions)

Do NOT review against hardcoded rules. Derive conventions from the codebase
itself by reading siblings of each changed file. This applies even to small
diffs — a one-line change to a service file still gets reviewed against the
service patterns in that directory.

For each changed file:

1. **Find 2-3 sibling files** — same directory first, then same layer
   (service, controller, job, model, serializer, spec). Prefer
   recently-modified ones:
   ```bash
   ls <dir>
   git log --oneline -20 -- <dir>
   ```
2. **Read them in full** — not excerpts. You need structure, naming,
   imports, error handling, test style.
3. **Extract the patterns actually in use:**
   - Naming: full words vs abbreviations? (`organization` vs `org`)
   - Namespacing: `Domain::Action` folders, or root-level?
   - Service/job shape: `Class.new(args).call`, class methods, modules?
   - Method size: what's typical? what's the max you see?
   - Comments: present or absent?
   - Error handling: rescue style, custom errors, silent vs logged?
   - Test style: `double()` vs `instance_double`, `context "when X"` vs
     `describe`, factory traits, request helpers (`auth_headers`,
     `json_response`)?
   - Serializer style: explicit `as_json`, key naming?
   - Tenant/scope handling: how do siblings scope queries?
   - Concurrency: locks, idempotency keys, retries — what patterns exist?

If siblings themselves are inconsistent, surface that as a meta-finding and
ask which is canonical. Do not pick one silently.

If this is a greenfield directory with no siblings, say so explicitly and
fall back to the nearest analogous layer (e.g., a new `app/services/foo/`
falls back to other `app/services/*/` directories).

### 3. Read Project Instructions (`AGENTS.md` / `CLAUDE.md`) as Context, Not Ground Truth

Read the project's `AGENTS.md` / `CLAUDE.md` files (root, subdirectories) for
stated rules. Treat them as inputs alongside the sibling evidence:

- **Project instructions align with the codebase** → cite both when flagging deviations.
- **Project instructions conflict with the codebase** → flag BOTH the diff and the
  existing inconsistency. Surface the conflict; ask the user which is
  canonical. Do not silently pick one.

### 4. Review Checklist

#### Correctness
- [ ] Does the code do what it claims to do?
- [ ] Are edge cases handled?
- [ ] Are there any logic errors?

#### Security
- [ ] SQL injection vulnerabilities?
- [ ] XSS vulnerabilities?
- [ ] Sensitive data exposure?
- [ ] Authentication/authorization issues?

#### Performance
- [ ] N+1 queries?
- [ ] Unnecessary database calls?
- [ ] Memory leaks?
- [ ] Blocking operations?

#### Convention Conformance (evidence-driven)

Every item below MUST cite a sibling file:line as evidence. A finding
without a citation is not a finding — drop it.

- [ ] Naming matches siblings (no abbreviations if siblings spell them out)
- [ ] Namespacing matches the domain folder convention used elsewhere
- [ ] Service/job shape matches (`.new.call` vs class method vs module)
- [ ] Method size in line with typical sibling methods
- [ ] Comments only where siblings have them (default: none)
- [ ] Error handling style matches (rescue + log, custom error class, etc.)
- [ ] Test style matches (double type, context phrasing, helper usage,
      factory traits)
- [ ] Tenant/scope handling shaped like siblings do it
- [ ] No new root-level service/job if siblings are all namespaced
- [ ] Old method/path removed when a new one replaces it
- [ ] Serializer keys and `as_json` shape match siblings

#### Testing
- [ ] Tests exist for new functionality
- [ ] Tests cover edge cases
- [ ] Test structure matches sibling specs (cite file:line)

#### Operational Concerns
For significant changes, also run the `operational-review` skill. Quick checks:
- [ ] Idempotent where sibling jobs/APIs are idempotent?
- [ ] Rollback path exists?
- [ ] Failure modes handled (not silently rescued)?
- [ ] Observability matches what siblings emit (logs, metrics)?

### 5. Output Format

```markdown
## Code Review Summary

**Files Changed:** [count]
**Risk Level:** LOW | MEDIUM | HIGH
**Rollback Complexity:** Simple | Moderate | Complex
**Siblings Consulted:** [list the file paths you read for convention basis]

### Critical Issues
- [file:line] [issue description]

### Convention Deviations
Each finding MUST cite a sibling file:line as evidence.

- [file:line] uses `MentionCreator.run(...)`; siblings use
  `Class.new(args).call` shape (see
  `app/services/customers/create.rb:1`,
  `app/services/mentions/validate.rb:1`)
- [file:line] abbreviates `org`; codebase uses `organization`
  (see `app/models/organization.rb`,
  `app/services/organizations/update.rb:12`)
- [file:line] adds explanatory comment; sibling files in this
  directory contain no comments (sampled
  `app/services/customers/*.rb`)

### Instruction / Codebase Conflicts
- [rule from AGENTS.md / CLAUDE.md] vs [actual pattern in code at file:line] —
  which is canonical?

### Failure Modes to Consider
- [scenario]: [what happens]

### Operational Gaps
- [missing observability/logging/idempotency, with sibling evidence
  of what's expected]

### Suggestions
- [file:line] [suggestion, with sibling evidence where relevant]

### Positive Notes
- [what was done well, ideally with sibling comparison]

### Questions
- [clarifying questions for the author]
```

## Guidelines

- A convention finding without sibling-file evidence is invalid — drop it
- When siblings disagree, surface the inconsistency; do not pick a winner
- Never invent a rule the codebase doesn't actually follow
- Project instructions (`AGENTS.md` / `CLAUDE.md`) are an input; the codebase is
  the source of truth. When they conflict, flag both
- Be constructive, not critical
- Explain WHY something is an issue and cite the precedent
- Distinguish blocking issues from nice-to-haves
- Display the FULL review output — never summarize
- Think like Joe Armstrong about failure modes
- Consider who debugs this at 3am

## Empirical Language Checks

Language-specific concerns (Ruby, JS, etc.) must be checked against siblings,
not against a static list. Examples of what to derive from neighbors:

- **Ruby/Rails:** strong params usage, service object shape, Sidekiq job
  idempotency style, rescue + log patterns, factory traits, RSpec doubles
- **JavaScript/TypeScript:** type strictness level, async/await vs promise
  style, hook usage rules, test framework idioms

If the codebase does it one way, the diff should too. If the codebase
doesn't do it at all, don't invent the requirement.

## Universally Red Flags

These are flagged regardless of codebase patterns — they are unsafe
everywhere:

- Hardcoded secrets or credentials
- SQL built via string interpolation on user input
- Unscoped queries in a multi-tenant codebase
- Silent failures (rescue swallowing the exception with no log)
- Race conditions in code that mutates shared state
- Missing indexes on queried columns
- Destructive migrations without rollback path

For anything else (idempotency, observability, naming, comments,
abstractions), defer to what siblings actually do.
