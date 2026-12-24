---
name: assessment
description: Comprehensive, evidence-based code assessment. Evaluates correctness, design, reliability, and testability with weighted scores. Spawns multiple subagents for thorough analysis. Runs tests and linter. Kent Beck and Martin Fowler would approve.
---

# Assessment Skill

Comprehensive, evidence-based code assessment. Your job is to evaluate source code, not praise it.

## Core Principle

> Evidence beats opinion. Precision beats coverage. Fewer, deeper insights are better than generic checklists.

If something is unclear, say so. If code is good, say why with evidence. No fluff.

## Two Stages — Hard Boundary

This skill has two stages with a **mandatory stop** between them:

| Stage | Phases | Mode | The agent may... |
|-------|--------|------|------------------|
| **1. Assessment** | 1-5 | Read-only | Read, analyze, score, report findings |
| **STOP** | — | — | **Present findings. Ask user. Wait.** |
| **2. Action** | 6 | Write | Create tasks, implement fixes the user approved |

**The agent MUST NOT write or modify any source code until the user has responded with their action plan.**
The assessment is a report. The user decides what to do with it. No exceptions.

## Execution Model — Context Protection

**Run the entire Stage 1 (Phases 1-5) as a single subagent when supported by your harness.**

The main thread MUST:
1. Spawn ONE general-purpose subagent (`Agent`/`Task` in Claude, `spawn_agent` in Codex, `invoke_subagent` in Antigravity) with the full assessment task (target file, scope, any user context)
2. The subagent runs all 5 phases internally (including its own parallel subagents for Phase 4)
3. The subagent returns the complete formatted assessment report
4. Display the subagent's output **VERBATIM** — never summarize
5. Handle Stage 2 (finding-by-finding user interaction) in the main thread

If the active harness cannot spawn nested subagents, run Phases 1-5 sequentially without skipping any phase or editing code.

**The subagent's prompt must include the full skill instructions** so it follows the same phases, scoring, and output format.

## When to Use

- Before merging significant code
- When inheriting unfamiliar code
- Periodic codebase health checks
- Evaluating code quality objectively
- When you need a thorough, structured assessment

## Primary Goals (Priority Order)

1. **Correctness & edge cases** — Does the code behave correctly in real-world conditions?
2. **Test coverage** — Are the important paths tested? Are tests meaningful, not just padding?
3. **Maintainability & clarity** — Can another engineer safely modify this in 6 months?
4. **Reliability & failure modes** — Only concrete failure scenarios (data loss, silent corruption), NOT generic "add logging"
5. **Security & data safety** — Only if applicable and visible in the code
6. **Performance** — Only if a concrete issue is observable

Do NOT optimize for style unless it impacts the goals above. Do NOT report generic observability gaps as findings.

---

## Stage 1: Assessment (Phases 1-5) — READ ONLY

**CRITICAL:** Do NOT skip phases. Do NOT start evaluating code until you understand the system it lives in.
**CRITICAL:** Do NOT fix, edit, or implement ANYTHING during Stage 1. This is a read-only investigation.

---

### Phase 1: Understand the Codebase (BEFORE reading target file)

**Goal:** Know what kind of system this is, what patterns it uses, and how code typically flows.

The agent MUST gather this context FIRST:

```
1. Read project instructions (AGENTS.md / CLAUDE.md) or README if present
2. Identify the tech stack (framework, language version, key libraries)
3. Understand the directory structure and conventions
4. Check for existing patterns (how are similar things done elsewhere?)
```

**Spawn Read-Only Exploration Subagent (Codebase Explorer):**
```
Prompt: "Before I assess [target file], help me understand this codebase:
1. What is this project? (SaaS app, library, CLI tool, etc.)
2. What's the tech stack? (framework, key libraries, patterns)
3. What's the directory structure convention?
4. Are there similar files I should look at for comparison?
5. What testing patterns exist? (test framework, coverage, conventions)
6. Any project-specific conventions in AGENTS.md / CLAUDE.md or docs?"
```

**Output from Phase 1:**
- Project type and purpose
- Tech stack summary
- Key conventions identified
- Similar files for pattern comparison

---

### Phase 2: Understand the Target Code's Context

**Goal:** Know what the target code does, who uses it, and what it depends on BEFORE judging it.

The agent MUST map these relationships:

**Spawn Read-Only Exploration Subagent (Dependency Mapper):**
```
Prompt: "Map all relationships for [target file]:

UPSTREAM (what this code depends on):
- What does it import?
- What external services/APIs does it call?
- What configuration does it read?

DOWNSTREAM (what depends on this code):
- What files import/use this code?
- How many callers exist?
- Is this a leaf node or a critical path?

SIBLINGS (related code):
- Are there similar files doing similar things?
- What patterns do sibling files follow that this one should?

Return: file paths, line numbers, and relationship type for each."
```

**Output from Phase 2:**
- List of all imports/dependencies
- List of all callers/consumers
- Integration points and data flow
- Similar code for pattern comparison

---

### Phase 3: Run Mechanical Checks

**Goal:** Get objective data from automated tools.

Run the project's documented test, coverage, and linter commands verbatim from `AGENTS.md` / `CLAUDE.md` (for example `dip rspec` / `dip bundle exec rubocop` inside `api/`, or `npm run test` / `npm run lint` inside `frontend/`). Never chain runners with `||` (which masks a failing suite) and never fall back to host Ruby in containerized repos:

```bash
# Run only the command(s) declared by the project, once each
# e.g. Rails (dip): cd api && dip rspec && dip bundle exec rubocop
# e.g. Node:        cd frontend && npm run test -- --coverage && npm run lint
```

**Also check:**
- Does the target file have dedicated tests?
- What's the coverage for this specific file?
- Are there linter warnings specific to this file?

**Output from Phase 3:**
- Test pass/fail counts
- Coverage percentage (overall and for target file)
- Linter errors/warnings (overall and for target file)
- Whether dedicated tests exist for target

---

### Phase 4: Deep Analysis (Multi-Agent)

**Goal:** Get expert-level analysis from multiple perspectives.

**NOW read the target file completely.** No skimming.

Spawn these three subagents **IN PARALLEL**:

#### Subagent 1: Distinguished Engineer Review (`distinguished-engineer` agent if available)
```
Prompt: "Review [target file] with full context:

CODEBASE CONTEXT:
[Include summary from Phase 1]

DEPENDENCY CONTEXT:
[Include summary from Phase 2]

THE CODE:
[Include full file content]

Challenge the design:
1. Is this the simplest solution? What would you delete?
2. What hidden complexity exists?
3. What assumptions could break?
4. What's the 10x better way?
5. Who debugs this at 3am?
6. Does this follow the patterns established elsewhere in this codebase?

Be direct. No fluff."
```

#### Subagent 2: Failure Mode Analyst (read-only/general-purpose)
```
Prompt: "Analyze failure modes for [target file].

INTEGRATION CONTEXT:
[Include callers and dependencies from Phase 2]

THE CODE:
[Include full file content]

Analyze EXCLUSIVELY:
1. Nil/missing/malformed inputs - What if callers pass bad data?
2. Duplicate execution/race conditions - What if called twice rapidly?
3. Partial failures - What if dependencies fail mid-operation?
4. Time-related issues - Timeouts, stale data, ordering?
5. State inconsistency - Can state get corrupted?

For each scenario: Expected behavior vs Actual behavior.
List CONCRETE scenarios, not generic concerns."
```

#### Subagent 3: Test Coverage Analyst (read-only/general-purpose)
```
Prompt: "Analyze test coverage for [target file].

EXISTING TESTS:
[Include test file content if exists, or note 'No dedicated tests']

TEST RESULTS:
[Include relevant test output from Phase 3]

THE CODE:
[Include full file content]

Analyze:
1. What code paths are tested?
2. What code paths are NOT tested?
3. What edge cases are missing?
4. Are the existing tests meaningful or just coverage padding?

Propose specific tests that would catch real bugs."
```

**Output from Phase 4:**
- Design concerns with evidence
- Failure mode scenarios
- Test coverage gaps

---

### Phase 5: Synthesize and Score

**Goal:** Combine all findings into structured assessment.

Score each category 0-10. Be honest. Score what you see, not what's missing from a theoretical ideal.

| Category | Weight | Score | Weighted |
|----------|--------|-------|----------|
| Correctness & edge cases | 30% | X/10 | X.X |
| Design & architecture | 20% | X/10 | X.X |
| Readability & intent clarity | 15% | X/10 | X.X |
| Testability / existing tests | 15% | X/10 | X.X |
| Reliability & failure handling | 10% | X/10 | X.X |
| Security & performance | 10% | X/10 | X.X |
| **TOTAL** | 100% | | **X.X/10** |

### Scoring Guidance

- **9-10**: Excellent. Well-tested, clear intent, handles edge cases, production-ready. This is what good engineering looks like — do not treat it as unattainable.
- **7-8**: Good. Minor gaps but solid overall. Ship with confidence.
- **5-6**: Mediocre. Notable gaps in testing or error handling.
- **3-4**: Problematic. Significant issues need addressing before shipping.
- **0-2**: Broken or dangerous. Block until fixed.

**Calibration rule:** If the code has good test coverage, handles its edge cases, and reads clearly — that's an 8-9. Do NOT deduct points for hypothetical improvements or missing observability. Only deduct for concrete, demonstrable issues.

**Each score MUST have justification citing specific evidence.**

---

## ==================== STOP ====================
## Stage 1 ends here. Present the full assessment.
## Do NOT proceed to Stage 2 until the user responds.
## ==============================================

After presenting the assessment output (everything from Phases 1-5), ask:

> Ready to work on individual findings? I'll present them one by one and you can decide what to do with each. At the end I'll create a todo list and resolve them.

**Wait for the user to confirm before presenting the first finding.**

Then present findings **one at a time**, waiting for the user's decision on each before showing the next.

**For each finding, present a self-contained block with:**

1. **Header** with ID, severity, and short title
2. **Evidence** — the file:line and the problematic code snippet
3. **Impact** — 1-2 sentences on what goes wrong and why it matters
4. **Proposed fix** — the concrete change, shown as code or clear description
5. A line asking: "fix, skip, or your own instructions?"

**Then STOP and wait for the user's response before presenting the next finding.**

**Example — first finding presented alone:**

```
### F1 — Must-fix: Uncaught nil on API response

`sync_account_insights.rb:47`
```ruby
data = response.body["data"]
data.each do |metric|  # raises NoMethodError if data is nil
```

If Instagram returns empty or malformed JSON, `data` is nil and `.each` crashes
the entire sync job. No retry, no partial save — full data loss for this run.

**Proposed fix:** Guard with early return:
```ruby
data = response.body["data"]
return log_warn("No data in response for #{account.id}") if data.blank?
```

fix, skip, or your own instructions?
```

After the user responds (e.g., "fix"), present F2. After F2's response, present F3. And so on.

**After ALL findings have been presented and the user has responded to each one**:

1. Create tasks (using your task/todo tool if available, or an explicit checklist) for every finding the user approved
2. Work through the task list in finding-ID order

**CRITICAL:** Do NOT batch findings. Do NOT present F2 before the user has responded to F1. Do NOT create tasks or implement anything until every finding has a user decision.

---

## Stage 2: Action (Phase 6) — USER DIRECTED

### Phase 6: Implement User Decisions

**Goal:** Execute the user's action plan. Only items the user approved.

**Precondition:** Every finding has been presented one-by-one and the user has responded to each. If any finding is still pending a response, do NOT proceed.

After all responses are collected:

1. **Create tasks** for each finding the user marked as "fix" or gave custom instructions for:
   - Subject: the finding ID and short description (e.g., "F1: Fix uncaught nil error in sync service")
   - Description: the full finding details + the user's instructions if any
   - Skipped items get no task

2. **Work through the task list in finding-ID order**, marking each task in_progress → completed as it goes.

3. **For each fix**, follow the finding's "Minimal Fix Direction" unless the user gave different instructions.

**CRITICAL:** Do NOT implement anything the user marked as "skip". Do NOT change the approach unless the user said to.

---

## Finding Requirements (Mandatory)

Every issue or improvement — including nice-to-have — MUST include ALL of:

### 1. Evidence
Quote the relevant snippet or clearly identify file:line.

### 2. Why It Matters
Describe the REAL impact (bug, future risk, operational cost, confusion).

### 3. Minimal Fix Direction
Prefer small, safe changes. Avoid rewrites unless unavoidable.

### 4. Test That Would Catch This
Describe a concrete test (unit, integration, or edge case).

**If any of these are missing, the finding is incomplete.** See [references/examples.md](references/examples.md) for concrete good vs bad finding examples.

---

## Hard Constraints

- **Do NOT edit, write, or modify any source code during Stage 1 (Phases 1-5).** The assessment is read-only. No exceptions.
- **Do NOT skip the user prompt between Stage 1 and Stage 2.** You MUST present findings and wait for the user's response before implementing anything.
- Do NOT assume missing context — you MUST gather it in Phases 1-2
- Do NOT invent requirements
- If something depends on context you couldn't gather, FLAG IT EXPLICITLY
- Do NOT produce "best practices" lists without tying them to THIS code
- Do NOT skip phases — context gathering is mandatory
- Prefer precision over coverage
- **Follow existing conventions** — Before proposing fixes or tests, read sibling files to understand how the codebase does things. Do NOT introduce patterns, assertion styles, helper methods, or testing strategies that are not already used in the project. Match the existing style exactly.

---

## Failure-Mode Analysis (Required Section)

Explicitly analyze how the code behaves under:

1. **Nil/missing/malformed inputs** — missing params, unexpected types
2. **Duplicate execution/retries/race conditions** — idempotency, concurrent calls, shared state races
3. **Partial failures (external services, I/O, background jobs)** — DB write failures, timeouts, mid-execution crashes
4. **Time-related issues** — stale data, timeouts, ordering dependencies
5. **State inconsistency or transaction boundaries** — atomicity, interruptions, orphaned records

List CONCRETE scenarios with expected behavior.

---

## Testing Evaluation (Required Section)

### Gap Analysis
Identify what existing tests miss: untested branches, missing edge cases, integration gaps.

### Propose Specific Tests

**CRITICAL:** Before proposing any test, read 2-3 existing spec files in the same directory. Match their exact conventions: how they set up doubles, how they structure contexts, what assertion patterns they use.

- **3 Unit Tests:** `[Test name]: [What it proves]`
- **2 Integration Tests:** `[Test name]: [What it proves]`
- **1 Nasty Edge-Case Test:** `[Test name]: [What it proves]` — The "what could go wrong" test

---

## Assumptions & Unknowns (Required Section)

- **Cannot Conclude From Code Alone:** what's unclear or depends on external factors
- **Risks If Assumptions Wrong:** what breaks if assumptions are incorrect
- **Questions For Author:** specific questions before approving

---

## Output Format (Strict)

```markdown
## Executive Summary
[Max 5 lines. What is this code? What's the verdict? What's the single biggest issue?]

## Codebase Context
[Brief summary of what you learned in Phase 1-2: project type, tech stack, how target fits in]

## Dependency Map
- **Imports:** [what this code depends on]
- **Callers:** [what depends on this code - count and key files]
- **Similar code:** [sibling files for pattern comparison]

## Scores

| Category | Weight | Score | Weighted | Justification |
|----------|--------|-------|----------|---------------|
| Correctness & edge cases | 30% | X/10 | X.X | [brief reason] |
| Design & architecture | 20% | X/10 | X.X | [brief reason] |
| Readability & intent clarity | 15% | X/10 | X.X | [brief reason] |
| Testability / existing tests | 15% | X/10 | X.X | [brief reason] |
| Reliability & failure handling | 10% | X/10 | X.X | [brief reason] |
| Security & performance | 10% | X/10 | X.X | [brief reason] |
| **TOTAL** | 100% | | **X.X/10** | |

## Test Results
- Overall: [pass/fail counts]
- Target file tests: [exist? pass/fail?]
- Coverage: [percentage if available]

## Linter Results
- Overall: [error/warning counts]
- Target file: [specific issues]

## Must-Fix Issues
[Blocking issues. Prefix ID: F1, F2, F3... Each with: Evidence, Why It Matters, Fix Direction, Test]

## Should-Fix Issues
[Important but not blocking. Continue numbering. Same full format.]

## Nice-to-Have Improvements
[Minor improvements. Continue numbering. Same full format. No shortcuts.]

## Failure-Mode Analysis
[Concrete scenarios under each failure category]

## Testing Recommendations
- Gap Analysis: [what's missing]
- 3 Unit Tests: [specific proposals]
- 2 Integration Tests: [specific proposals]
- 1 Nasty Edge-Case: [specific proposal]

## Assumptions & Unknowns
- Cannot conclude: [list]
- Risks if wrong: [list]
- Questions for author: [list]

## Action Summary

| ID | Severity | Finding |
|----|----------|---------|
| F1 | Must-fix | [short description] |
| ... | ... | ... |
```

---

## Anti-Patterns (Do NOT Do These)

### Noise Findings — NEVER Report These
- **"Missing logger/logging"** — Unless there's a specific failure scenario where data is lost silently
- **"Add monitoring/observability"** — Generic observability advice is not a code defect
- **"Consider adding metrics"** — Not a finding
- **"Missing error notification"** — Unless errors are actively swallowed with no trace
- Any suggestion that starts with "Consider..." or "You might want to..." — either it's a real issue or it's not

### Other Anti-Patterns
- Generic "you should add error handling" without specific evidence
- "Consider using X pattern" without explaining why it matters HERE
- Style nitpicks that don't affect correctness/maintainability
- Praise without evidence
- Speculation about problems that might exist
- Best practices lists not tied to specific code
- Vague concerns ("this could be improved")
- **Skipping context gathering and jumping straight to code review**
- **Evaluating code without understanding what calls it or what it calls**
- **Proposing tests or fixes that use patterns not found in the existing codebase**
- **Implementing fixes without asking the user first** — Stage 1 ends with output. Full stop. Stage 2 starts only after user input.

---

## Quality Bar

### Before presenting the assessment (end of Stage 1), verify:
- [ ] Phases 1-4 completed
- [ ] Every finding (including nice-to-have) has all 4 required elements and an ID (`F1`, `F2`, ...)
- [ ] Scores have justification with specific evidence
- [ ] Failure-mode analysis covers all 5 categories with concrete scenarios
- [ ] Testing recommendations are specific and match sibling conventions
- [ ] Assumptions are explicitly flagged; no generic advice; Action Summary table included
- [ ] Kent Beck, Martin Fowler, and Joe Armstrong would approve

### Before implementing anything (Stage 2 gate), verify:
- [ ] Assessment was presented in full and each finding was presented one-by-one
- [ ] User responded to EVERY finding before any task was created
- [ ] Tasks were created ONLY for findings the user approved
- [ ] No source code was modified during Stage 1

---

## Communication Style

- Write clearly. Short sentences. No fluff. No filler words.
- Direct. Technical. Evidence-based.
- Do not soften criticism. Do not over-praise.
