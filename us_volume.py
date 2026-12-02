import json, time, requests, pandas as pd, numpy as np
js=json.load(open('out/nfl_scan.json')); o=pd.DataFrame(js['rows']); meta=js['meta']
o['start']=o.game.map(lambda g: meta[g]['start'])
first=sorted(o.start.unique())[:1]; g0=o[o.start.isin(first)].game.unique()
sunday=[g for g in o.game.unique() if meta[g]['date']=='2026-12-06'][:2]
sel=o[o.game.isin(list(g0)+sunday)].copy()
sel=sel[(sel.kind=='win')|sel.fair.between(.15,.85)]
print('games',list(g0)+sunday,'rungs',len(sel))
s=requests.Session(); rows=[]
for r in sel.itertuples():
    for _ in range(4):
        x=s.get(f'https://gateway.polymarket.us/v1/markets/{r.slug}/bbo',timeout=8)
        if x.status_code==200: break
        time.sleep(2.5)
    if x.status_code!=200: continue
    d=x.json()['marketData']
    rows.append(dict(game=r.game,kind=r.kind,k=r.k,fair=r.fair,bid=r.bid,ask=r.ask,traded=float(d.get('sharesTraded') or 0),oi=float(d.get('openInterest') or 0)))
    time.sleep(0.7)
V=pd.DataFrame(rows); V.to_csv('out/us_volume.csv',index=False)
print(V.groupby(['game','kind']).agg(rungs=('k','size'),traded_total=('traded','sum'),traded_median=('traded','median'),rungs_with_trades=('traded',lambda x:(x>0).sum()),oi=('oi','sum'),width=('ask',lambda a:0)).drop(columns='width').round(0).to_string())
V['width']=V.ask-V.bid
print('by book width:'); print(V[V.kind!='win'].groupby(pd.cut(V[V.kind!='win'].width,[0,.021,.05,.2])).agg(rungs=('k','size'),traded_median=('traded','median'),traded_mean=('traded','mean')).round(0).to_string())
