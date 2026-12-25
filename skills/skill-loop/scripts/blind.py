"""Set up a blind comparison:  python blind.py <pair-name> --before <file or folder> --after <file or folder> [--dir blind] [--seconds 2]
Copies both to <dir>/<pair-name>/A and /B in a random order, with plain names (01.png, 02.mp4), and writes the answer to
<dir>/_keys/<pair-name>.json, which judges are never told about. Folders: every picture, clip, document, and text file in them, in name order. Anything left out is printed.
Clips also get a contact sheet (one frame every --seconds), so a judge can read them.
  python blind.py reveal <pair-name> [--dir blind]"""
import argparse, json, random, shutil, subprocess, sys
from pathlib import Path
if sys.argv[1:2] == ['reveal']:
    d = sys.argv[sys.argv.index('--dir') + 1] if '--dir' in sys.argv else 'blind'; print((Path(d) / '_keys' / (sys.argv[2] + '.json')).read_text()); sys.exit()
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('name'); ap.add_argument('--before', required=True); ap.add_argument('--after', required=True); ap.add_argument('--dir', default='blind'); ap.add_argument('--seconds', type=float, default=2); a = ap.parse_args()
OK = {'.png', '.jpg', '.jpeg', '.webp', '.mp4', '.webm', '.gif', '.svg', '.txt', '.md', '.html', '.pdf', '.csv', '.tsv', '.json', '.docx', '.xlsx', '.pptx', '.mp3', '.wav'}; root = Path(a.dir); order = random.sample(['before', 'after'], 2)
for side, which in zip('AB', order):
    src = Path(getattr(a, which)); out = root / a.name / side; out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()): sys.exit(f'{out} is not empty. Use a new pair name.')
    files = sorted(f for f in src.iterdir() if f.suffix.lower() in OK) if src.is_dir() else [src]
    if not files: sys.exit(f'nothing to compare in {src}')
    left = [f.name + ('/' if f.is_dir() else '') for f in sorted(src.iterdir()) if f not in files] if src.is_dir() else []
    if left: print(f'LEFT OUT of {which}, the judges will not see: {", ".join(left)}')
    if any(f.suffix.lower() in ('.mp4', '.webm') for f in files) and not shutil.which('ffmpeg'): sys.exit('Comparing videos needs ffmpeg. Install it from ffmpeg.org, then run this again.')
    for i, f in enumerate(files, 1):
        t = out / f'{i:02d}{f.suffix.lower()}'; shutil.copyfile(f, t)
        if t.suffix in ('.mp4', '.webm'):
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(t), '-vf', f"fps=1/{a.seconds},scale=360:-2,tile=layout=5x4:padding=6", '-q:v', '3', str(out / f'{i:02d}-sheet-%02d.jpg')], check=True)
(root / '_keys').mkdir(exist_ok=True); (root / '_keys' / f'{a.name}.json').write_text(json.dumps(dict(zip('AB', order))))
print(f'{root / a.name}: A and B are ready')
