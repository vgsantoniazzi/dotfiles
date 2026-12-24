---
name: conformance-review
description: Check a change against the thing that was asked for and against how this codebase already writes its code and its specs. Fans out subagents per axis over the diff, the original ask, and the sibling files, then runs a second pass over what the first missed. Manual invoke only, never auto-fires.
---

# Conformance Review

Two questions, in this order:

1. Does the change do what was asked - all of it, and only it?
2. Does it look like the code already around it - implementation and specs?

Question one outranks question two. A change that solved a different problem
neatly is worse than one that solved the right problem untidily.

## The rule everything hangs on

> A convention is what the repo already does, not what a style guide says. Every
> conformance finding cites a sibling file that does it differently. No citation,
> no finding.

Fidelity findings work the same way: they cite the ask, verbatim. Not a
paraphrase of it. Paraphrase is where scope creep gets laundered.

## Not this

- `code-review` is one pass over a diff looking for anything. This is many passes
  looking for two things: drift from the ask, and drift from the codebase.
- Bugs are out of scope. If a divergence is also a bug, note it in a line and
  move on. Do not chase it.

## Step 1 - Capture the ask and the change

Yourself, before spawning anything.

- **The ask, verbatim, into the scratchpad.** The user's own words, not your
  restatement. Where the ask is not in reach - reviewing someone else's branch -
  fall back to the PR body, the issue, or the commit messages, and say which. If
  there is nothing to check against, say so plainly and skip the Fidelity agent
  rather than inventing an intent to measure against.
- Diff to a scratchpad file. Files, line counts, sub-projects.
- List every new file, class, public method and spec, and every rename or deletion.

## Step 2 - Build the neighbour map

The input subagents cannot produce on their own and will skip if you do not hand it
to them.

For each changed file find the two to four closest existing siblings: same
directory, same layer, same kind of object. For each changed or new spec, the
specs of those siblings. Write the map to the scratchpad as
`changed file -> its neighbours`.

**A changed file with no sibling is itself a finding.** A new pattern is entering
the repo. Mark it and carry it to Step 5.

## Step 3 - Fan out

Spawn subagents concurrently in a single turn. Code and specs get separate
subagents. A subagent handed both reviews the code and skims the specs, every
time.

**Fidelity runs on every review.** The rest are picked by what the diff touches -
a spec-only change does not need Structure. Under ~50 changed lines, Fidelity plus
one or two axes is the whole review; do not spawn six subagents at a rename.

| Subagent | Looks for |
|---|---|
| **Fidelity** | Against the verbatim ask, in both directions. **Missing:** everything asked for that is not in the diff, including parts quietly narrowed. **Unasked:** everything in the diff nobody asked for - extra flags, defaults, config, safeguards, abstractions, error handling, tests for imagined cases. **Leftovers:** an old path replaced by a new one and not deleted. |
| **Naming** | Class, method, variable, file and directory names against sibling vocabulary. Abbreviations. Domain words used differently than the neighbours use them. |
| **Structure** | Does this kind of logic live where the neighbours put it? Object shape, method ordering, public surface, delegation, what the base class or concern already provides. |
| **Failure paths** | How do the neighbours raise, rescue, log, report and return on failure? Does the change match, or invent its own? |
| **Spec style** | Structure and wording of `describe`/`context`, factory and transient usage, doubles and stubbing style, shared examples and helpers the neighbours use. |
| **Spec coverage shape** | Not "is it tested" - what do the sibling specs assert that this one does not? The neighbours define the expected shape of coverage. |
| **Edges** | Serializer keys, i18n keys, route and endpoint shape, migration style, config, generated files. Where drift hides because nobody greps it. |

### Prompt contract

Every subagent gets, and must be told to use:

- its axis as the only thing it owns; the diff; the neighbour map; and for
  Fidelity, the verbatim ask
- **read the neighbours first, then the change.** Not the other way round
- per conformance finding: `file:line`, what the change does, what the sibling
  does instead, the sibling's `file:line`
- per fidelity finding: `file:line`, and the words from the ask it violates, or
  the explicit note that no words in the ask cover it
- no bugs, no praise, no summary of the change, no style opinion that cannot
  point at a sibling
- zero findings is a real answer, and a respected one

## Step 4 - Second pass

Fresh subagents. Give them the ask, the diff, the neighbour map, and **everything
pass one found**. The instruction: *"These are already taken. Find what they
missed."*

Point them at what single passes reliably miss:

- a part of the ask that was narrowed so smoothly nothing reads as absent
- the spec that was never written at all, so nothing flags it
- a convention enforced by a shared example, concern or base class that the
  change simply does not use
- something renamed or removed, with callers still on the old shape
- the edges from the table above, when Step 3 was scoped narrower

Run this pass even when pass one came back clean. Especially then.

## Step 5 - Report

Four buckets. All four appear every time, even when empty.

**Missing or unasked.** First, because it outranks the rest. Per finding: which
it is, `file:line`, and the words from the ask - or the absence of any.

**Diverges.** Per finding: `file:line`, what it does, what the sibling does,
`sibling:line`. Quote the subagent verbatim. Never soften a finding into a
suggestion.

**No precedent.** The change introduces a pattern nothing else in the repo uses.
Not wrong. But it is a decision, it is being made silently, and it becomes the
convention the next change copies.

**Checked and consistent.** Name the axes that came back clean. Without it the
report reads as "we found three things" instead of "we swept six axes, three were
clean."

Never merge the buckets and never drop a finding for being small. Cataloguing the
drift is the job. Deciding which drift matters is the user's.
