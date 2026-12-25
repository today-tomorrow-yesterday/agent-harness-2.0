"""Build the before and after page of a skill loop:  python dashboard.py <loop.json> --out <folder>
Writes <folder>/index.html and copies the pictures and clips next to it. Open index.html in any browser.
The shape of loop.json is in references/dashboard.md. Every number shown is worked out here from the measured runs."""
import argparse, html, json, re, shutil, statistics as st, subprocess, sys
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8')
e = lambda s: html.escape(str(s), quote=True)
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('loop'); ap.add_argument('--out', required=True); a = ap.parse_args()
src = Path(a.loop).resolve(); D = json.loads(src.read_text(encoding='utf8')); out = Path(a.out); (out / 'media').mkdir(parents=True, exist_ok=True)
R = json.loads((src.parent / D['results']).read_text(encoding='utf8')) if D.get('results') else {}
M = [('minutes', 'Time'), ('actions', 'Actions'), ('cost', 'Cost')]
def fmt(k, v):
    if k == 'minutes': return f'{round(v * 60)} s' if v < 1.5 else f'{v:.1f} min'
    return f'${v:.2f}' if k == 'cost' else f'{v:g}'
def runs(side): return [R[x] if isinstance(x, str) else x for x in side['runs']]
def mid(side): return {k: st.median(r[k] for r in runs(side)) for k, _ in M}
def drop(b, x): return round((1 - x / b) * 100) if b else 0
def word(p): return f'{p}% less' if p > 0 else (f'{-p}% more' if p < 0 else 'the same')
def media(p, tag):
    f = (src.parent / p).resolve(); name = re.sub(r'[^a-z0-9]+', '-', tag.lower()).strip('-')
    if not f.exists(): sys.exit(f'missing output file: {f}')
    if f.suffix.lower() in ('.mp4', '.webm'):
        if not shutil.which('ffmpeg'): sys.exit('Videos on the page need ffmpeg. Install it from ffmpeg.org, then run this again.')
        o, poster = out / 'media' / (name + '.mp4'), out / 'media' / (name + '.jpg')
        if not o.exists() or o.stat().st_mtime < f.stat().st_mtime:
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(f), '-vf', "scale='min(720,iw)':-2", '-c:v', 'libx264', '-crf', '24', '-preset', 'slow', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', str(o)], check=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '1', '-i', str(o), '-frames:v', '1', '-q:v', '3', str(poster)], check=True)
        return f'<video controls preload="none" playsinline poster="media/{poster.name}" src="media/{o.name}"></video>'
    if f.suffix.lower() in ('.pdf', '.docx', '.xlsx', '.pptx', '.html', '.mp3', '.wav'): sys.exit(f'{f.name} can not go on the page. Use a picture, a video, or a text file of it.')
    if f.suffix.lower() not in ('.png', '.jpg', '.jpeg', '.webp', '.gif'): return f'<pre>{e(f.read_text(encoding="utf8"))}</pre>'
    try: from PIL import Image
    except ImportError: sys.exit('Pictures on the page need Pillow. Run: python -m pip install pillow')
    im = Image.open(f).convert('RGB'); im.thumbnail((1400, 2400)); o = out / 'media' / (name + '.jpg'); im.save(o, quality=86); return f'<img loading="lazy" src="media/{o.name}" alt="{e(tag)}">'

S = D['skills']
for s in S: s['b'], s['a'] = mid(s['before']), mid(s['after']); s['id'] = re.sub(r'[^a-z0-9]+', '-', s['name'].lower()).strip('-')
tot = {k: (sum(s['b'][k] for s in S), sum(s['a'][k] for s in S)) for k, _ in M}
def bars(k):
    row = lambda s: f'''<li><a href="#{s['id']}">{e(s['name'])}</a><span class="v">{fmt(k, s['b'][k])} <i>to</i> <b>{fmt(k, s['a'][k])}</b></span><span class="track" role="img" aria-label="{word(drop(s['b'][k], s['a'][k]))}"><span style="width:{min(100, s['a'][k] / s['b'][k] * 100):.1f}%"></span></span></li>'''
    return '<ul class="bars">' + ''.join(row(s) for s in S) + '</ul>'
def section(s):
    n = lambda side: f"{len(runs(side))} run" + ('s' if len(runs(side)) > 1 else '')
    figs = ''.join(f'<div><dt>{t}</dt><dd>{fmt(k, s["b"][k])} <i>to</i> <b>{fmt(k, s["a"][k])}</b></dd><small>{word(drop(s["b"][k], s["a"][k]))}</small></div>' for k, t in M)
    q = s.get('quality') or {}
    judge = (f'<div class="judge"><p class="score"><span>{q["before"]}</span> <i>to</i> <b>{q["after"]}</b> <small>out of 10, from {q["judges"]} blind judges</small></p><p>{e(q["verdict"])}</p>' + ''.join(f'<blockquote>{e(x)}</blockquote>' for x in q.get('quotes', [])) + '</div>') if q else ''
    outs = ''.join(f'<figure class="{e(o.get("shape", "wide"))}"><figcaption>{e(o["caption"])}</figcaption><div><p>Before</p>{media(o["before"], s["id"] + "-" + str(i) + "-before")}</div><div><p class="now">After</p>{media(o["after"], s["id"] + "-" + str(i) + "-after")}</div></figure>' for i, o in enumerate(s.get('outputs', []), 1))
    rounds = ''.join(f'<tr><td>{e(r["label"])}</td>' + ''.join(f'<td>{fmt(k, (R[r["run"]] if isinstance(r["run"], str) else r["run"])[k])}</td>' for k, _ in M) + f'<td>{e(r["note"])}</td></tr>' for r in s.get('rounds', []))
    return f'''<section id="{s['id']}"><h2>{e(s['name'])}</h2><p class="job">{e(s['job'])}</p><dl>{figs}</dl><p class="n">{'One run before and one after.' if len(s['before']['runs']) == len(s['after']['runs']) == 1 else 'From ' + n(s['before']) + ' before and ' + n(s['after']) + ' after. More than one run shows the middle value.'}{' ' + e(s['note']) if s.get('note') else ''}</p>
<div class="two"><div><h3>What changed</h3><ul>{''.join(f'<li>{e(c)}</li>' for c in s['changes'])}</ul></div>{'<div><h3>Did the output hold?</h3>' + judge + '</div>' if judge else ''}</div>{outs}
{'<details><summary>Every round</summary><div class="scroll"><table class="stack"><thead><tr><th>Round</th><th>Time</th><th>Actions</th><th>Cost</th><th>What happened</th></tr></thead><tbody>' + rounds + '</tbody></table></div></details>' if rounds else ''}</section>'''
big = ''.join(f'<div><dt>{t}</dt><dd>{fmt(k, tot[k][1])}</dd><small>was {fmt(k, tot[k][0])}, {word(drop(*tot[k]))}</small></div>' for k, t in M)
lists = ''.join(f'<div><h3>{e(t)}</h3><ul>' + ''.join(f'<li>{e(x)}</li>' for x in D[k]) + '</ul></div>' for k, t in (('unproven', 'What this does not prove'), ('next', 'Your part')) if D.get(k))
page = f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(D['title'])}</title>
<meta name="claude:search" content="{e(D.get('search', D['headline'] + ' A before and after dashboard of skills: time, actions, and cost, with both outputs side by side.'))}">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700&display=swap"><style>
:root{{color-scheme:light dark;--bg:light-dark(#fff,#07121c);--ink:light-dark(#07121c,#f2f7fb);--dim:light-dark(#51626f,#9fb2c1);--line:light-dark(#d9e2e9,#1f3445);--track:light-dark(#c3ced7,#3a5163);--blue:light-dark(#0e8fd0,#37bdf8);--soft:light-dark(#eef7fd,#0d1f2e)}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box;min-width:0}}html{{scroll-padding-top:16px}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Montserrat,"Segoe UI",sans-serif;overflow-x:clip}}
header{{background:#07121c;color:#fff;padding:clamp(32px,5vw,72px) max(5vw,16px)}}header>*,main,footer>*{{max-width:1240px;margin-inline:auto}}
h1{{font-size:clamp(32px,4.6vw,52px);line-height:1.06;margin:0 auto 14px;font-weight:700;letter-spacing:-.02em;text-wrap:balance}}header p{{color:#b9cbd8;margin-block:0}}header p span{{display:block;max-width:68ch}}
header dl{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:24px;margin-block:36px 0}}dt{{font-weight:600}}dd{{margin:0;font-variant-numeric:tabular-nums}}header dd{{font-size:clamp(28px,5.4vw,68px);font-weight:700;line-height:1.1;color:#37bdf8;letter-spacing:-.03em}}header small{{color:#b9cbd8;font-size:14px}}
main{{padding:clamp(28px,4vw,56px) max(5vw,16px);max-width:calc(1240px + 10vw)}}h2{{font-size:clamp(26px,3vw,36px);line-height:1.1;margin:0 0 6px;letter-spacing:-.02em}}h3{{font-size:17px;margin:0 0 8px}}i{{font-style:normal;color:var(--dim);font-weight:400}}
.three{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:36px}}.bars{{list-style:none;margin:0;padding:0}}.bars li{{display:grid;grid-template-columns:1fr auto;gap:2px 12px;padding:9px 0;font-size:15px}}.bars a{{color:inherit;text-decoration-color:var(--line);text-underline-offset:3px}}.v{{font-variant-numeric:tabular-nums;white-space:nowrap}}
.track{{grid-column:1/-1;height:12px;background:var(--track);border-radius:0 4px 4px 0;display:block}}.track span{{display:block;height:100%;background:var(--blue);border-radius:0 4px 4px 0;box-shadow:2px 0 0 var(--bg)}}.key{{color:var(--dim);font-size:14px;margin:4px 0 20px}}.key s{{display:inline-block;width:22px;height:10px;border-radius:2px;margin:0 6px 0 0;background:var(--blue)}}.key s+span+s{{background:var(--track);margin-left:16px}}
section{{border-top:1px solid var(--line);margin-top:clamp(36px,5vw,64px);padding-top:clamp(28px,4vw,48px)}}.job{{margin:0 0 20px;max-width:72ch;color:var(--dim)}}section dl{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;margin:0}}section dt{{color:var(--dim);font-size:15px}}section dd{{font-size:clamp(17px,2.5vw,28px);line-height:1.25}}section dd b{{color:var(--blue)}}section small{{font-size:14px;color:var(--dim)}}.n{{font-size:14px;color:var(--dim);margin:14px 0 26px;max-width:80ch}}
.two{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:36px}}ul{{padding-left:20px;margin:0}}li+li{{margin-top:6px}}.bars li+li{{margin:0}}.judge{{background:var(--soft);padding:18px 20px;border-radius:10px}}.judge p{{margin:0 0 8px}}.score{{font-size:28px;font-weight:600;line-height:1.2}}.score b{{color:var(--blue)}}.score small{{font-weight:400}}blockquote{{margin:10px 0 0;color:var(--dim);font-size:15px}}
figure{{margin:32px 0 0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 20px;align-items:start}}figcaption{{grid-column:1/-1;font-weight:600}}figure p{{margin:0 0 6px;font-size:14px;color:var(--dim)}}figure .now{{color:var(--ink);font-weight:600}}img,video{{display:block;width:100%;height:auto;border-radius:6px;background:var(--soft)}}figure.tall{{max-width:760px}}figure.stack{{grid-template-columns:1fr}}pre{{margin:0;font:13px/1.5 ui-monospace,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;max-height:520px;overflow:auto;background:var(--soft);padding:14px;border-radius:6px}}
details{{margin-top:26px}}summary{{cursor:pointer;font-weight:600;min-height:44px;display:flex;align-items:center;text-decoration:underline;text-underline-offset:4px;text-decoration-color:var(--line)}}.scroll{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:15px}}th,td{{text-align:left;padding:9px 14px 9px 0;border-top:1px solid var(--line);vertical-align:top}}th{{border:0;color:var(--dim);font-weight:600}}td:nth-child(-n+4){{white-space:nowrap;font-variant-numeric:tabular-nums}}
footer{{background:var(--soft);padding:clamp(28px,4vw,56px) max(5vw,16px)}}
@media(max-width:600px){{figure:not(.tall){{grid-template-columns:1fr}}.stack thead{{display:none}}.stack tr{{display:grid;padding-block:10px}}.stack td{{display:flow-root;border:0;padding:3px 0 3px 8em;white-space:normal!important}}.stack td::before{{content:attr(data-l);float:left;width:7.5em;margin-left:-8em;color:var(--dim)}}}}
</style></head><body><header><h1>{e(D['headline'])}</h1><p><span>{e(D['lede'])}</span></p><dl>{big}</dl></header>
<main><h2>{'Same job, before and after' if len(S) == 1 else 'Every skill, same job, before and after'}</h2><p class="key"><s></s><span>After, as a share of before</span><s></s><span>Saved</span></p><div class="three">{''.join(f'<div><h3>{t}</h3>{bars(k)}</div>' for k, t in M)}</div>{''.join(section(s) for s in S)}</main>
<footer><div class="two">{lists}</div></footer>
<script>{{for(const c of document.querySelectorAll('table.stack td'))c.dataset.l=c.closest('table').rows[0].cells[c.cellIndex].textContent}}</script></body></html>'''
(out / 'index.html').write_text(page, encoding='utf8')
for k, t in M: print(f'{t}: {fmt(k, tot[k][0])} to {fmt(k, tot[k][1])}, {word(drop(*tot[k]))}')
print(out / 'index.html', f'{len(page) // 1024} KB,', len(list((out / "media").iterdir())), 'media files')
