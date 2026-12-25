---
name: skill-loop
description: Use when the user says "skill loop", "skill loop on X", or asks to make a skill faster, cheaper, or more efficient without losing quality, benchmark a skill, or prove a skill got better. Runs the skill on a real job, measures time, actions, and cost, finds the waste, improves a copy, reruns the same job, has fresh judges compare the outputs blind, and repeats until it stops improving. Ends with a before and after page and the better skill installed. Not for writing a new skill from nothing.
argument-hint: "[skill name] [the job to test it on, optional]"
---

# Skill loop

Make one skill faster, cheaper, and shorter in steps, and prove its output is as good or better. The skill being improved is **$ARGUMENTS**. If that is empty, ask which skill, and suggest one they use often. Several names mean one loop each.

Below, `$B` is `${CLAUDE_SKILL_DIR}/scripts` (write the full path in each command), and `<w>` is `skill-loop/<skill>/` in the folder you were opened in. All work happens in `<w>`, never in the installed skill. Use `python3` where `python` isn't found. On Windows, set `PYTHONUTF8=1`.

## 1. Learn how it really runs

```bash
python $B/bench.py history <skill>          # past sessions that used it: how often, how long, how many actions
```

Find the skill in `skills/<skill>/` (this harness repo), then `.claude/skills/<skill>/`, then `~/.claude/skills/<skill>/`. A skill that came from a plugin gets its own copy, because the plugin's next update would overwrite your changes. Read the skill, its references, and its scripts. Then pick one real job:
- a real request, word for word, with an input that is still available
- typical, and small enough to run about five times
- nothing that can't be taken back: no posting, sending, or paid generation

Show the user the job in one or two sentences, and say that a loop runs the skill about five times plus two judges. Go on once they agree. If they already named the job and told you to go, don't ask.

Copy the skill to `<w>/before` and `<w>/after`. If it works inside its own repo, clone that repo twice and disable the push address.

If there is no agent called `skill-runner`, copy `${CLAUDE_SKILL_DIR}/agents/skill-runner.md` to `.claude/agents/` (or `~/.claude/agents/` when this skill is installed there). A new agent only loads in a new session, so see section 5.

## 2. Measure it as it is

Start one agent (`subagent_type: general-purpose`, on the model the user normally runs this skill with) with this prompt, and nothing that hints at your ideas:

> First read `<rules>` and obey it. The skill is `<w>/before/SKILL.md`; read it and follow it. Your OUT folder is `<w>/out/before-1`. The request: "<the job>"

Write full paths in it. `<rules>` is `${CLAUDE_SKILL_DIR}/references/bench-rules.md`. If an earlier result of the same job exists, name that folder as off limits. Run nothing heavy beside a benchmark.

The agent's ID comes back when it starts or finishes.

```bash
python $B/bench.py measure <agent-id> --label before-1 --save <w>/results.json
python $B/bench.py steps <agent-id>         # every action in order
python $B/bench.py waste <agent-id>         # slowest steps, biggest reads, thinking time against tool time
```

Open the output and look at it yourself. This is the quality bar. If a run takes under two minutes, run the old version twice, because short runs vary the most. Then tell the user what one run used, and what the whole loop should use (about seven times that). The cost is the API list price. People on a subscription don't pay it, but the runs count toward their limits.

## 3. Find the waste

Read [references/levers.md](references/levers.md). It lists what has worked, with measured savings. Put every action from `steps` in one of these:

| Kind | Fix |
|---|---|
| Work only judgment can do (writing, choosing, looking) | Keep it. Give it better material sooner |
| Work a script can do the same way every time | Script it |
| Code the agent wrote for itself | Save it as a tool. It will be written again next time |
| Reading rules it never used | Move them to a file with "read this when" |
| Waiting | Run it in the background or in parallel |
| Asking the same source twice | One gather command, all at once |
| Fixing a mistake the tools could have caught | Teach the tool to catch or repair it |

Write the three biggest in `<w>/LOOP.md` with the saving you expect. Do those first. If there is little waste, say so and stop. A good result can be "this skill is fine."

## 4. Change the copy

- Edit `<w>/after` only. One theme per round (one kind of waste, even if it covers two of your three), so you know what worked.
- Test each new script by itself before an agent uses it, on more than the benchmark's own input.
- When you shorten the instructions, move the old text into reference files word for word, then prove it:

```bash
python $B/coverage.py <w>/before <w>/after     # lists every original line that is gone
```

- A step that a script now does can go. List it in `LOOP.md` with the script that replaced it. Everything else `coverage.py` prints must come back.
- A test agent reads the page as a plain file, so `${CLAUDE_SKILL_DIR}` is not filled in. Tell it in the prompt which folder that is.
- Never cut a quality rule, a check, or a look at the result to save time. Make it cheaper instead.
- Never tune to the benchmark's answer. A script may not know anything about this one job.

## 5. Run it again and compare

The same prompt with `after`, and a new OUT folder. When the changed skill sets `agent: skill-runner`, run it with that agent type. If it isn't loaded yet, ask the user to start a new session and say "continue the skill loop on <skill>", or test the other changes first with the same agent type as before. Then say on the page that the smaller agent wasn't tested. `<w>/LOOP.md` holds where you are, so keep it current. Then:

1. Measure it with a new label, and read `steps` again. New waste shows up once the old waste is gone.
2. Look at the output next to the before.
3. When it looks equal or better, get blind judges (section 6).

Another round is worth it while the last one saved over 15% of time or cost, or the output lost anything. Stop after two rounds that didn't. Run the final version at least twice, because one run can be 40% off by luck, and report the middle of the runs you kept. Never report only the best.

## 6. Blind judges

```bash
python $B/blind.py <pair> --before <file or folder> --after <file or folder> --dir <w>/blind    # random A and B, plain names, contact sheets for videos
```

Compare the first run of the final version, never the best one. If the script prints LEFT OUT, make sure no deliverable is on that list. Start two fresh agents that know only the job, the input the job worked from (a transcript, a brief), the skill's own quality rules, and the A and B folders. One looks at A first, the other at B. Only you open the key: `python $B/blind.py reveal <pair> --dir <w>/blind`.

> Two people did this job. Judge only what you see in these two folders and the input, and open nothing else. Score each from 1 to 10 on <the skill's own quality rules>, list every defect with where it is, and say which one you would hand over, A, B, or a tie. Say how sure you are.

Tell judges nothing about how either one was made or what a fact should be. The original input is fine, because they need it to check facts. A judge who got a hint is stopped and replaced. `after` passes when it wins or ties. When it loses, the reason is the next round's work. Keep every verdict, the lost ones too.

## 7. Show it and install it

```bash
python $B/dashboard.py <w>/loop.json --out <w>/report          # format: references/dashboard.md
```

Tell the user to open `<w>/report/index.html` in their browser. It shows time, actions, and cost before and after, both outputs side by side, the judges' words, and what wasn't proven.

Ask before you install, unless they already told you to. Then:
1. Copy the installed skill to `skill-loop/old/<skill>-<date>/`, outside the skills folder, so it can be put back.
2. Copy `after` in. Files that are in the installed skill but not in `after` move to the same `old` folder. Fix any path that pointed at the work folder, and run one command from it.
3. If the skill lives in a shared repo, pull it first. Someone may have added rules since you copied it: merge every new line, and prove it with `coverage.py`. Show the user the change before you push it.
4. Add what you learned to the end of `references/levers.md`, one line with the number.

Tell the user the result in this order: what got better, in numbers; whether the output held; what you couldn't prove; how to go back; and anything they have to do.

## Honest numbers

- Same job, same model, same rules, before and after. Say so when they differ.
- Say how much came from the smaller starting context and how much from the skill itself.
- A benchmark that skips a paid or public step says which one.
- A round that made things worse goes on the page too.
- Rules added after the last judging are named as not judged.
