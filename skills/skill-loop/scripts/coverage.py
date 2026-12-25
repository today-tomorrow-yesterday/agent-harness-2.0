"""Prove a shortened skill lost nothing:  python coverage.py <before folder> <after folder>
Every non-blank line of the old .md files must exist somewhere in the new ones (case, spacing, and heading level ignored).
Exits 1 when lines are missing, and prints them, so each one is a decision and not an accident."""
import re, sys
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8')
norm = lambda s: re.sub(r'\s+', ' ', re.sub(r'^#+\s*', '', s.strip())).lower()
b, a = map(Path, sys.argv[1:3])
have = {norm(l) for f in a.rglob('*.md') for l in f.read_text(encoding='utf8').splitlines()}
total = lost = 0
for f in sorted(b.rglob('*.md')):
    for i, l in enumerate(f.read_text(encoding='utf8').splitlines(), 1):
        if norm(l) in ('', '---', '```'): continue
        total += 1
        if norm(l) not in have: lost += 1; print(f'GONE {f.relative_to(b)}:{i}  {l.strip()[:170]}')
size = lambda d: (d / 'SKILL.md').stat().st_size
print(f'{total} lines, {lost} gone. Main page {size(b):,} to {size(a):,} bytes.')
sys.exit(bool(lost))
