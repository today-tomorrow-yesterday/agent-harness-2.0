"""Measure Claude Code runs from their transcripts.
  python bench.py history <skill>                                    past sessions that used the skill
  python bench.py measure <agent-id> [--label L] [--save results.json]   minutes, actions, turns, tokens, API-price cost
  python bench.py steps   <agent-id> [width]                         every action in order, with its minute and turn
  python bench.py waste   <agent-id> [n]                             slowest steps, biggest reads, model time against tool time
Costs are what the run would cost at API list prices, from prices.json. On a subscription you don't pay them, but they show how much of your limit a run uses."""
import json,sys,os,glob,collections,argparse,statistics,datetime as dt
sys.stdout.reconfigure(encoding='utf-8',errors='replace')
HOME=os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude')
PR=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'prices.json'),encoding='utf-8'))
def price(m):
    k=max((k for k in PR if k in m),key=len,default=None)
    if not k:raise SystemExit(f'No price for the model {m}. Add one line for it to scripts/prices.json.')
    return PR[k]
def P(t): return dt.datetime.fromisoformat(t.replace('Z','+00:00')).timestamp()
def find(a):
    if os.path.exists(a): return a
    g=glob.glob(os.path.join(HOME,'projects/*/*/subagents/**/agent-*%s*.jsonl'%a),recursive=True)
    if not g: raise SystemExit('no transcript for '+a)
    return g[0]
def measure(f):
    msgs={};tools=collections.Counter();ids=set();ts=[];kids=[]
    for l in open(f,encoding='utf-8',errors='ignore'):
        try:o=json.loads(l)
        except:continue
        if o.get('type') not in('assistant','user') or not o.get('timestamp'):continue
        ts.append(P(o['timestamp']));m=o.get('message')or{}
        if o['type']=='assistant':
            for b in m.get('content')or[]:
                if isinstance(b,dict) and b.get('type')=='tool_use' and b['id'] not in ids:
                    ids.add(b['id']);tools[b['name']]+=1
            if m.get('usage') and m.get('model')!='<synthetic>': msgs[m['id']]=(m['usage'],m['model'])
        r=o.get('toolUseResult')
        if isinstance(r,dict) and r.get('agentId'): kids.append(r['agentId'])
    c=collections.Counter();cost=0;first=None;peak=0
    for u,mo in msgs.values():
        i,o_,cr=u.get('input_tokens')or 0,u.get('output_tokens')or 0,u.get('cache_read_input_tokens')or 0
        cc=u.get('cache_creation')or{};w1=cc.get('ephemeral_1h_input_tokens')or 0;w=u.get('cache_creation_input_tokens')or 0;w5=w-w1
        p=price(mo)
        if 'haiku-5-5' in mo and i+cr+w>100000:p=tuple(x*5 for x in p)
        cost+=(i*p[0]+o_*p[1]+cr*p[2]+w5*p[3]+w1*p[4])/1e6
        c.update(input=i,output=o_,cache_read=cr,cache_write=w);t=i+cr+w;first=first or t;peak=max(peak,t)
    r=dict(minutes=round((ts[-1]-ts[0])/60,2),actions=sum(tools.values()),turns=len(msgs),cost=round(cost,3),start_ctx=first,peak_ctx=peak,**c,tools=dict(tools))
    for k in set(kids):
        x=measure(find(k))
        for a in('actions','turns','cost','input','output','cache_read','cache_write'): r[a]=round(r[a]+x[a],3)
    return r

def lines(f):
    for l in open(f,encoding='utf8',errors='ignore'):
        try:o=json.loads(l)
        except Exception:continue
        if o.get('type') in('assistant','user') and o.get('timestamp'):yield o,P(o['timestamp']),(o.get('message')or{}).get('content')
def steps(f,w=260):
    t0=None;seen={}
    for o,t,c in lines(f):
        t0=t0 or t
        if o['type']=='assistant' and isinstance(c,list):
            k=seen.setdefault(o['message']['id'],len(seen)+1)
            for b in c:
                if b.get('type')=='tool_use':print(f"{(t-t0)/60:5.1f}m t{k} {b['name']} {b['input'].get('description','')} :: "+json.dumps({x:v for x,v in b['input'].items() if x!='description'},ensure_ascii=False)[:w])
def waste(f,n=14):
    use={};rows=[];llm=0;last=None
    for o,t,c in lines(f):
        if o['type']=='assistant':
            if last:llm+=t-last
            for b in c or []:
                if isinstance(b,dict) and b.get('type')=='tool_use':use[b['id']]=(b,t)
        elif isinstance(c,list):
            for b in c:
                if isinstance(b,dict) and b.get('type')=='tool_result' and b.get('tool_use_id') in use:
                    u,t0=use[b['tool_use_id']];rows.append((t-t0,len(json.dumps(b.get('content'))),u['name'],json.dumps(u['input'],ensure_ascii=False)))
        last=t
    print(f'model {llm/60:.1f} min, tools {sum(r[0] for r in rows)/60:.1f} min (tools that ran side by side are counted twice)')
    show=lambda r:print(f'{r[0]:6.0f}s {r[1]//1000:5d}k {r[2]:6s} {r[3][:230]}')
    print('-- slowest');[show(r) for r in sorted(rows,key=lambda r:-r[0])[:n]]
    print('-- biggest results (images left out)');[show(r) for r in sorted([r for r in rows if r[1]<200000],key=lambda r:-r[1])[:n//2]]
def history(skill):
    """Sessions where the skill was called, and the length and actions from that call to the next thing the user typed."""
    rows=[]
    # every session lists every skill's name, so look for a real call, as raw bytes, before parsing anything
    from concurrent.futures import ThreadPoolExecutor
    marks=[m.encode() for m in (f'<command-name>/{skill}<',f'<command-name>{skill}<',f'"skill":"{skill}"',f'"skill": "{skill}"')]
    def used(f):
        try:
            tail=b''
            with open(f,'rb') as h:
                while c:=h.read(1<<24):
                    c=tail+c
                    if any(m in c for m in marks):return f
                    tail=c[-200:]
        except OSError:pass
    with ThreadPoolExecutor(12) as x:hits=[f for f in x.map(used,glob.glob(os.path.join(HOME,'projects/*/*.jsonl'))) if f]
    for f in hits:
        on=None;acts=0;last=None
        def close():
            if on and acts>3:rows.append((dt.datetime.fromtimestamp(on).strftime('%Y-%m-%d'),(last-on)/60,acts,os.path.basename(f)[:8]))
        for o,t,c in lines(f):
            if o.get('isSidechain'):continue
            txt=c if isinstance(c,str) else ' '.join(b.get('text','') for b in c or [] if isinstance(b,dict) and b.get('type')=='text')
            called=f'<command-name>/{skill}<' in txt or f'<command-name>{skill}<' in txt
            if o['type']=='assistant' and isinstance(c,list):
                for b in c:
                    if b.get('type')=='tool_use':
                        acts+=1
                        if b['name']=='Skill' and b['input'].get('skill')==skill:called=True
            elif o['type']=='user' and txt.strip() and not o.get('isMeta') and not called and not txt.lstrip().startswith('<') and on:close();on=None
            if called and not on:on=t;acts=0
            last=t
        close()
    rows.sort()
    if not rows:print('No past session found. Pick a job you would really ask for.');return
    print(f"{len(rows)} runs. Middle run: {statistics.median(r[1] for r in rows):.0f} min, {statistics.median(r[2] for r in rows):.0f} actions")
    for r in rows[-15:]:print(f'{r[0]}  {r[1]:6.1f} min  {r[2]:4d} actions  session {r[3]}')
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd',choices=['history','measure','steps','waste']);ap.add_argument('id');ap.add_argument('n',nargs='?',type=int);ap.add_argument('--label');ap.add_argument('--save');a=ap.parse_args()
    if a.cmd=='history':history(a.id)
    elif a.cmd=='steps':steps(find(a.id),a.n or 260)
    elif a.cmd=='waste':waste(find(a.id),a.n or 14)
    else:
        r=measure(find(a.id));print(json.dumps(r))
        if a.save:
            d=json.load(open(a.save)) if os.path.exists(a.save) else {};d[a.label or a.id]=dict(id=a.id,**r);json.dump(d,open(a.save,'w'),indent=1)
