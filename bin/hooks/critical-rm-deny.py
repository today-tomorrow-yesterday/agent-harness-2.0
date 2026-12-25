"""
WHAT      PreToolUse hook (Bash, PowerShell). Refuses a delete that Claude Code itself would stop on: `rm` / `rmdir`
          (and PowerShell's Remove-Item family) aimed at a drive root, a direct child of a drive root, the home
          folder, or an unexpanded shell variable target. The agent gets the reason at once and carries on.
WHY       Claude Code asks before such a removal in every permission mode, bypass included, and no allow rule or hook
          "allow" can approve it. With nobody at the keyboard that prompt stalls the agent. A hook "deny" prevents
          the call before the prompt and returns the reason to the agent.
HOW       Drops heredoc bodies that are data, splits the command into simple commands, follows `cd` / `pushd` /
          `Set-Location`, and for each delete command resolves every target against the folder in force. Critical
          target: "deny". Anything else, or anything it cannot parse: prints nothing (the normal flow decides).
          It reads no file system and never raises: on any error it stays silent.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys

HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*['\"\\]?(\w+)['\"]?([^\n]*)\n.*?^[ \t]*\1[ \t]*$", re.S | re.M)
SHELL = r"(?:bash|sh|zsh|dash|ksh|pwsh|powershell|cmd)(?:\.exe)?\b"
SPLIT = re.compile(r"&&|\|\||[;|\n&]")
DELETE = {"rm", "rmdir", "del", "erase", "rd", "ri", "remove-item"}
MOVE = {"cd", "pushd", "set-location", "sl", "chdir"}
SKIP_FIRST = {"sudo", "command", "builtin", "exec", "time", "nohup"}
VALUE_FLAGS = {"-literalpath", "-path"}
OTHER_VALUE_FLAGS = {"-filter", "-include", "-exclude", "-erroraction", "-ea"}


def _strip_heredocs(cmd: str) -> str:
    def repl(m: re.Match) -> str:
        head = cmd[:m.start()]
        segment = re.split(r"[;&|]", head[head.rfind("\n") + 1:])[-1]
        if re.match(r"\s*(?:\w+=\S*\s+)*(?:sudo\s+)?" + SHELL, segment, re.I) or \
                re.search(r"\|\s*(?:sudo\s+)?" + SHELL, m.group(2), re.I):
            return m.group(0)
        return m.group(2) + "\n"
    return HEREDOC.sub(repl, cmd)


def _blank_quoted_separators(cmd: str) -> str:
    """Hide separators that sit inside quotes, so splitting does not cut a quoted string in two."""
    def repl(m: re.Match) -> str:
        return re.sub(r"[;&|\n]", " ", m.group(0))
    return re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", repl, cmd)


def _words(segment: str) -> list[str]:
    segment = re.sub(r"\\(?=[\w.~$*-])", "/", segment)
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def _norm(path: str, cwd: str) -> str:
    p = path.strip()
    home = os.path.expanduser("~")
    if p in ("~", "$HOME", "${HOME}", "$env:USERPROFILE", "%USERPROFILE%"):
        return os.path.normpath(home)
    for prefix in ("~/", "~\\", "$HOME/", "${HOME}/", "$env:USERPROFILE\\", "$env:USERPROFILE/"):
        if p.startswith(prefix):
            return os.path.normpath(os.path.join(home, p[len(prefix):]))
    m = re.match(r"^/([a-zA-Z])(/.*)?$", p)
    if m:
        return os.path.normpath(f"{m.group(1).upper()}:{m.group(2) or '/'}")
    if p.startswith("/"):
        return "POSIX:" + (re.sub(r"/+", "/", p).rstrip("/") or "/")
    if re.match(r"^[a-zA-Z]:", p):
        if len(p) == 2:
            p += "\\"
        return os.path.normpath(p)
    if cwd.startswith("POSIX:"):
        return "POSIX:" + (re.sub(r"/+", "/", cwd[6:].rstrip("/") + "/" + p).rstrip("/") or "/")
    return os.path.normpath(os.path.join(cwd or os.getcwd(), p))


def _critical(norm: str) -> bool:
    if norm.startswith("POSIX:"):
        parts = [x for x in norm[6:].split("/") if x]
        return len(parts) <= 1
    drive, tail = os.path.splitdrive(norm)
    parts = [x for x in re.split(r"[\\/]+", tail) if x]
    if drive and len(parts) <= 1:
        return True
    return os.path.normcase(norm) == os.path.normcase(os.path.normpath(os.path.expanduser("~")))


def _targets(words: list[str]) -> list[str]:
    out, skip, take = [], False, False
    for w in words:
        low = w.lower()
        if skip:
            skip = False
            continue
        if take:
            out.append(w)
            take = False
            continue
        if low in VALUE_FLAGS:
            take = True
        elif low in OTHER_VALUE_FLAGS:
            skip = True
        elif w.startswith("-") and not re.match(r"^-?[a-zA-Z]:", w):
            continue
        else:
            out.append(w)
    return out


_HOME_FORM = re.compile(r"^(?:\$HOME|\$\{HOME\}|\$env:USERPROFILE)(?:[\\/]|$)")


def decide(command: str, cwd: str) -> tuple[str, str] | None:
    text = _blank_quoted_separators(_strip_heredocs(command))
    here = os.path.normpath(cwd) if cwd else os.getcwd()
    for segment in SPLIT.split(text):
        words = _words(segment)
        while words and (words[0].lower() in SKIP_FIRST or re.fullmatch(r"\w+=\S*", words[0])):
            words = words[1:]
        if not words:
            continue
        head = os.path.basename(words[0]).lower()
        if head.endswith(".exe"):
            head = head[:-4]
        if head in MOVE:
            args = _targets(words[1:])
            if args:
                here = _norm(args[0], here)
            continue
        if head not in DELETE:
            continue
        for target in _targets(words[1:]):
            norm = _norm(target, here)
            if _critical(norm):
                return target, "top"
            if head in ("rm", "rmdir") and re.search(r"[$`]", target) and not _HOME_FORM.match(target):
                return target, "unread"
    return None


def main() -> None:
    if os.environ.get("HARNESS_HOOKS_DISABLED") == "1":
        return
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") not in ("Bash", "PowerShell"):
            return
        found = decide(str((data.get("tool_input") or {}).get("command") or ""), str(data.get("cwd") or ""))
    except Exception:
        return
    if found is None:
        return
    target, kind = found
    if kind == "top":
        reason = (f"Refused: deleting `{target}` touches the top of a drive or the home folder. Claude Code always "
                  "stops on such a delete with a prompt, and nobody may be there to answer it. Do not retry it. Leave "
                  "the file where it is and go on; keep scratch files inside your own work folder (a `.scratch/` "
                  "folder in the worktree), and pass text to commands through standard input instead of a scratch "
                  "file.")
    else:
        reason = (f"Refused: the delete target `{target}` is a variable or a command's output, so it cannot be "
                  "checked, and Claude Code stops on such a delete with a prompt nobody may be there to answer. If "
                  "the delete is needed, write the path out in full (a path inside your own work folder); otherwise "
                  "leave the file where it is and go on.")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
