# What makes a skill faster and cheaper

Measured by Nate Herk on six of his own skills in December 2026. Your numbers will differ. Biggest first.

## 1. Start small
Every agent starts by loading instructions, tools, and memory, and pays for them on every turn. The more tools and connectors you have, the bigger this is. On his setup a general agent started with about 117,000 tokens, and the `skill-runner` agent with about 55,000. In the skill's frontmatter: `context: fork` and `agent: skill-runner`. It saved 40 to 60% of the cost of short skills before anything else changed. On a fresh setup with few tools, expect much less.
Not for skills that talk back and forth with you, or that need a connector or a visible browser. A forked skill can't see the conversation, so the request has to carry everything.

## 2. One command to gather
Agents open sources one by one and think between each. A script that pulls everything in parallel and prints one digest replaced 10 to 15 actions in two of the skills. Print what a decision needs, never raw data. Keep it under 20,000 characters, or write a file to read: longer output gets trimmed and is then read again.

## 3. One command to finish
Build, check, export, and make the pictures to look at, in one go, and print only problems. Fixed text, links, and tags belong in the script, so they can't be mistyped.

## 4. A short main page
One skill's main page went from 157,000 characters to 12,000. Every old rule is still there, word for word, in files with a "read when" table. Put the rules that decide quality on the main page as a short list. Don't point at a file every run needs: that only adds a step.

## 5. Save the code it keeps writing
`bench.py steps` shows scripts an agent wrote for itself (page screenshots, contact sheets, data lookups). Each one is slow, new, and different every time. Make it a command with the skill.

## 6. Parallel and background
Independent pulls, checks, and renders run together. Slow steps with no decision in them start early in the background, while the agent plans.

## 7. Never redo finished work
Name each saved piece by a hash of everything it depends on, and reuse it while the hash holds. An unchanged 49-second video re-rendered in 2 seconds instead of 56. Prove it: the reused output and a full fresh one must match exactly.

## 8. Index what already exists
When a run searches old projects for footage, pages, or examples, build the index once: a sheet of pictures with names, and a file with paths.

## 9. Look once, at a good sheet
One labelled sheet of every slide or scene replaces ten single images. Keep the full-size look for the one place that matters. Never remove the look.

## 10. Let tools repair what they can prove
When an agent fixes the same thing by hand each run (an off-size crop, a wrong date format), measure it and fix it in the script, and print what was changed.

## 11. Say what not to do
"The tools explain their own errors, so there is no need to read their source" and "two rounds is enough" each removed several actions. Agents read source code when a command's help is thin.

## Traps
- One run proves little. The same skill varied from 2.0 to 3.6 minutes.
- Fewer actions can hide longer thinking. Check minutes and cost as well.
- A smaller model can be cheaper and worse. Change the model only as its own round, with judges.
- Delete nothing. Move old files aside.
- A test copy can hide a broken path. Run one command from the installed skill.
- Your own look is too kind. Several versions that looked fine lost to the old one with both judges.
- When two versions disagree on a number, work it out a third way.
- Turn each fault a judge names into a check in the tool, and prove the check fails on the version they saw.
- A shorter skill page can drop a habit the old one taught by example. Compare what the old run used against what the new page mentions.
- After the slow step is fixed, time the rest again. Something else is now the slowest.
- A rule can fight a check. Read new rules against the existing numbers.
- Never let a skill wait on a log for a word. If the word never comes, the loop runs forever. Run the command in the foreground with a long timeout.
- A judge can prefer an output for what it chose to say, not its finish. Then the fix is a rule about choosing.
- A new check can cry wolf. Plant a real fault and a harmless near miss, and prove it fails on one and passes on the other.

## What worked on your skills
Add one line per finished loop, with the number.
