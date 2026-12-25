# Skill Loop

A Claude Code skill that makes your other skills faster and cheaper, and checks that the output is still as good.

It runs your skill on a real job and measures it. Then it fixes a copy, runs the same job again, and has two fresh judges compare the results without knowing which one is new. If the new version loses, their reasons become the next round. If it wins or ties, you can install it.

## Install

1. Unzip this folder.
2. Open Claude Code in your project and say:

   > Install the skill in [path to the unzipped skill-loop folder]. Put it in .claude/skills/skill-loop, and copy agents/skill-runner.md into .claude/agents.

3. Start a new session so both load.

You need Claude Code and Python 3.9 or newer. Skills that make pictures also need Pillow (`python -m pip install pillow`), and skills that make videos need ffmpeg.

## Use it

> /skill-loop my-skill-name

You can name the job to test it on too:

> /skill-loop meeting-notes, test it on the transcript in notes/monday.txt

Start with a skill you use every week that takes more than a couple of minutes. A short, simple skill may have nothing worth fixing, and it will tell you that.

## Before you run it

- **It uses real usage.** One loop runs your skill about five times and adds two judges. Pick a small job. After the first run it tells you what the whole loop should use.
- **The cost it shows is the API list price.** On a Claude subscription you don't pay that amount, but the runs count toward your limits.
- **Test runs are told not to post, send, or buy anything.** That is an instruction, not a lock, so keep Claude Code's permission prompts on.
- **Your old skill is kept** in `skill-loop/old/`. To go back, ask Claude to put it back.

## What you get

A page at `skill-loop/<your skill>/report/index.html` with the time, actions, and cost before and after, both outputs side by side, what the judges said, and what wasn't proven.

## What it did for Nate

Six of his own skills, one run each, added up:

| | Before | After |
|---|---|---|
| Time | 92 min | 49 min |
| Actions | 272 | 180 |
| Cost at API prices | $19.18 | $8.95 |

The picture `how-it-works.png` shows the loop and the changes that helped most. Your results depend on how much waste your skill has.

## What's inside

| File | What it does |
|---|---|
| `SKILL.md` | The steps Claude follows |
| `scripts/bench.py` | Measures time, actions, and cost from Claude Code's own session files on your computer |
| `scripts/blind.py` | Shuffles the two outputs into A and B for the judges |
| `scripts/coverage.py` | Proves no rule was lost when a skill gets shorter |
| `scripts/dashboard.py` | Builds the before and after page |
| `scripts/prices.json` | Model prices. Add a line when a new model comes out |
| `references/levers.md` | What has worked, and the traps |
| `agents/skill-runner.md` | A small agent that starts with less to load |

The scripts don't send anything anywhere. The page loads its font from Google Fonts when you open it.
