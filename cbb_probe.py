#!/usr/bin/env python3
"""College basketball probe: Polymarket US (30s public snapshots) vs Kalshi live order book, thin games included."""
import json, re, time, sys, difflib, requests, threading
PUS='https://gateway.polymarket.us/v1'; K='https://api.elections.kalshi.com/trade-api/v2'
date, minutes = sys.argv[1], float(sys.argv[2])
s=requests.Session()
norm=lambda x: re.sub(r'[^a-z ]','',x.lower().replace('st.','state').replace('&',' and ')).strip()
us=[]; off=0
while off<80000:
    ms=s.get(f'{PUS}/markets?limit=500&offset={off}&closed=false&active=true',timeout=40).json().get('markets',[])
    if not ms: break
    us+=[m for m in ms if re.match(rf'aec-cbb-[a-z0-9]+-[a-z0-9]+-{date}$',m['slug'])]; off+=len(ms)
y,mo,d=date.split('-'); tag=f"{y[2:]}{['JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC'][int(mo)-1]}{d}"
for _ in range(6):
    r=s.get(f'{K}/markets?series_ticker=KXNCAAMBGAME&status=open&limit=1000',timeout=20)
    if r.status_code==200: break
    time.sleep(3)
ev={}
for m in r.json()['markets']:
    if tag in m['ticker']: ev.setdefault(m['event_ticker'],[]).append(m)
pairs=[]
for m in us:
    names=[norm((x.get('team') or {}).get('name') or '') for x in m.get('marketSides',[])]
    longn=[norm((x.get('team') or {}).get('name') or '') for x in m.get('marketSides',[]) if x.get('long')]
    if len(names)!=2 or not longn: continue
    best=None
    for e,mk in ev.items():
        if len(mk)!=2: continue
        kn=[norm(x['yes_sub_title']) for x in mk]
        sc=max(min(difflib.SequenceMatcher(None,names[0],kn[i]).ratio(),difflib.SequenceMatcher(None,names[1],kn[1-i]).ratio()) for i in (0,1))
        if sc>=0.82 and (best is None or sc>best[0]):
            tk=max(mk,key=lambda x: difflib.SequenceMatcher(None,longn[0],norm(x['yes_sub_title'])).ratio())
            best=(sc,tk['ticker'])
    if best: pairs.append((m['slug'],best[1]))
print(len(us),'US games,',len(ev),'Kalshi games,',len(pairs),'matched',flush=True)
f=open(f'rec/cbb_{date}.jsonl','a',buffering=1); lock=threading.Lock(); stop=False
def w(r):
    with lock: f.write(json.dumps(r,separators=(',',':'))+'\n')
def us_loop():
    ss=requests.Session(); sl=[p[0] for p in pairs]
    while not stop:
        t0=time.time()
        for i in range(0,len(sl),40):
            try:
                r=ss.get(f'{PUS}/markets?'+'&'.join('slug='+x for x in sl[i:i+40]),timeout=8)
                if r.status_code!=200: continue
                age=int(r.headers.get('Age',0)); now=time.time()
                for m in r.json().get('markets',[]):
                    q=lambda x: float(m[x]['value']) if m.get(x) and m[x].get('value') not in (None,'') else None
                    w({'t':round(now,2),'v':'us','g':m['slug'],'b':q('bestBidQuote'),'a':q('bestAskQuote'),'age':age})
            except Exception: pass
        time.sleep(max(0,8-(time.time()-t0)))
def k_loop():
    ss=requests.Session(); tk={p[1]:p[0] for p in pairs}; tl=list(tk)
    while not stop:
        t0=time.time()
        for i in range(0,len(tl),25):
            try:
                r=ss.get(f'{K}/markets/orderbooks?'+'&'.join('tickers='+x for x in tl[i:i+25]),timeout=8)
                if r.status_code!=200: time.sleep(0.4); continue
                now=time.time()
                for ob in r.json().get('orderbooks',[]):
                    o=ob.get('orderbook_fp') or {}; yv,nv=o.get('yes_dollars') or [],o.get('no_dollars') or []
                    w({'t':round(now,2),'v':'kalshi','g':tk.get(ob['ticker']),'b':float(yv[-1][0]) if yv else None,'bs':float(yv[-1][1]) if yv else 0,'a':round(1-float(nv[-1][0]),4) if nv else None,'as':float(nv[-1][1]) if nv else 0})
            except Exception: pass
        time.sleep(max(0,2.5-(time.time()-t0)))
for fn in (us_loop,k_loop): threading.Thread(target=fn,daemon=True).start()
time.sleep(minutes*60); stop=True
