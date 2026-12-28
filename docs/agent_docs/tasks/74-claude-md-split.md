# Group 74: Split CLAUDE.md

> **Status: `DONE`, merged to `dev` `2c42a6b4` 2026-12-27** (Derek: *"I also want to come back to that claude.md refactor because it seems important to do as well"*, then, with the new file in front of him, *"yeah, merge the claude.md split too when the fixes are in"*). Its branch, `feature/group-74-claude-md-split`, is deleted.
> **Risk:** LOW. Rules and tests only: no change to FCC, nothing to deploy. To undo it, revert the merge (`git revert -m 1 2c42a6b4`).

## The short version, for Derek

- **What was wrong.** Every chat, and every helper a chat starts, reads all of `CLAUDE.md` before anything else. It was 29 KB on 2026-10-01 and 566 KB now: about **210,000 tokens** (measured 2026-12-27; the 140,000 said on 2026-12-26 was a guess, and low). In the chat that built Group 71 and the two fixes after it, that was about **44% of all usage**.
- **What it is now.** A `CLAUDE.md` of about 6,000 tokens: what FCC is, what must never happen, how to run and test it, the rules that hold everywhere, and a table "working on X? read Y first". Everything else moved, word for word, into 29 files by topic in `.claude/rules/`, read when a task touches that topic.
- **Nothing was lost.** A script compared both sides sign by sign: every word of the old file has exactly one home. No rule was cut. Twelve pointers that led to a place of the old file ("the row above") name the new one, and one sentence of the short file was wrong and is put right (below).
- **Does it work?** Eight fresh Claudes got a task each and weren't told about the split; what each should find was written down first. Four had an everyday task: all read the right files before any code, and their plans held the rules. Four had a task that touches another topic by surprise (archive every spool in a place, add 5 g to a spool's used weight, a spool's QR code in Low stock, a picture for the README): all four plans held the very rule the task was picked to trip over. Each started at 23,000 tokens, where a helper starts at about 240,000 today, and even at the end none had reached that.
- **What it saves:** about a third of the usage of a chat like that one.
- **What could go wrong:** a rule isn't read when it should have been. Against that: the rules that must never be missed are in the short file itself; a topic's file also loads by itself when its code is opened with the Read tool; the open groups' task files name theirs; and the tests that hold many of the rules stay.

**Later, not in this group:** the topic files still hold each rule's history. A group that touches a topic can shorten its file (`completed-archive.md` has the history), one topic at a time, shown to Derek first. _(A 💡 item of its own in the buglist.)_

## What was built

- `CLAUDE.md`: about 17,000 characters. Its budget, groups, branches and PENDING DEREK sections are the old ones, whole.
- `.claude/rules/<topic>.md`: 29 files, the largest 33,600 characters. Each begins with `paths:`, the code whose opening loads it; one without `paths:` would load at every start. Each write to Spoolman is a `## Writes: …` section in its topic's file (`grep -n "^## Writes:" .claude/rules/*.md`), where it was a table's row of up to 40,000 characters.
- `inventory-hub/tests/test_rules_files.py`: `CLAUDE.md` under 25,000 characters, a rules file under 40,000 (Claude Code cuts one there) and a line under 4,000, every file in the table, every `paths:` entry a real file, every pointer from one file to another leading somewhere. So it can't quietly grow back.
- `inventory-hub/tests/test_spoolman_write_sites.py` reads the `## Writes:` sections where it read `CLAUDE.md`'s table.
- **What a check of the split found (the same day),** one helper reading the old file against the new ones for rules that a task from another topic would break without ever opening the file they are in:
  - Added to the short file, or to the part of a topic's file its row leads to: a write that changes a spool's weight holds the spool's lock, and archives it at 0 g; a place's list also holds the spools loaded from it; which readers answer an empty list for a failure, and what Spoolman does that you wouldn't expect; what a form sends; a question holds scans; a spool's QR on the screen is never `ID:`; a weight box has its own class; where a stored file, a shared setting and a library go; no picture of his inventory in the repo.
  - Put right: the short file said a spool is never loaded over another unasked. A toolhead's own label does swap them on an idle printer.
  - `locations.md` is a topic of its own, and `labels.md` stands apart from `print-queue.md` (together they were the largest file).
- **Used for real work the same evening:** eight fresh readers of the Feeds fix worked from the short file. One put two topic files in one `cat`, and the Bash tool showed only the first 2 KB: the short file says since then to read them one at a time with the Read tool, and the four readers after that had every file whole.
- The `work-group` and `finish-group` commands, the README, the review checklist and the open groups' task files (22, 34, 35, 37, 44, 56, 59, 60, 72, 73) name the rules to read.
- About 55 comments in the code and tests still say "CLAUDE.md": its table leads on from there.

The tools are git-ignored, in `.captures/claude-md-split/`: `split.py` (takes the old file apart and checks it), `short.md` (the new `CLAUDE.md`'s own text), `prove/` (the eight tasks, what they should find, their answers).

## What was measured (2026-12-27)

- 100,000 characters of `CLAUDE.md` are 37,367 tokens on `claude-opus-5-6`: two `claude -p` runs in empty scratch projects, one with that text as its `CLAUDE.md` (64,991 tokens at the start) and one without (27,624).
- 21 helpers of this project began with a context of 238,000 to 246,000 tokens. The eight fresh Claudes began at 23,000 and ended at 113,000 to 217,000, the rules and the code they read included.
- A topic's file loads by itself after the Read tool, `cat file` or `sed -n` of one file alone, a helper's Read too; not after `cd … && sed`, a pipe, several commands or the Grep tool, nor for a file in another checkout (Claude Code 2.1.325, tried in scratch projects). So the table has to do the work, and loading by itself is the safety net.
- From Claude Code's documentation the same day: `@imports` load at the start, so they save nothing; the Explore and Plan helpers read no `CLAUDE.md` at all.

## What to watch

In the first groups after it: did a chat miss a rule that is in a topic file? Then its line in the table, or the rule itself in the short file, is what to mend (the buglist, "Stuff to watch").
