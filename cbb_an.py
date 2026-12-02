import json, sys, numpy as np, pandas as pd
rows=[json.loads(l) for l in open(sys.argv[1])]; q=pd.DataFrame(rows)
us=q[(q.v=='us')&(q.age<=3)].copy(); us['t']=(us.t-us.age).round(1); us=us.sort_values('t')
k=q[q.v=='kalshi'].dropna(subset=['b','a']).sort_values('t')[['t','g','b','a','bs','as']].rename(columns={'b':'kb','a':'ka','bs':'kbs','as':'kas'})
X=pd.merge_asof(us[['t','g','b','a']],k,on='t',by='g',direction='nearest',tolerance=4).dropna(subset=['kb','ka'])
X['kw']=X.ka-X.kb; X=X[X.kw<=0.03]                      # only when Kalshi's own book is tight enough to be a reference
X['usw']=X.a-X.b; X['kmid']=(X.kb+X.ka)/2
live=X.groupby('g').kmid.transform(lambda s: s.max()-s.min())>=0.03      # price actually moving = game in play
X['live']=live
X['buy']=X.kb-X.a; X['sell']=X.b-X.ka; X['edge']=X[['buy','sell']].max(axis=1)
px=np.where(X.buy>=X.sell,X.a,X.b); X['fee_full']=0.11*px*(1-px); X['fee_api']=0.033*px*(1-px)
print(len(q),'rows |',X.g.nunique(),'games with fresh US snapshots and a tight Kalshi book |',len(X),'snapshots')
for lab,D in [('games in play',X[X.live]),('not yet moving',X[~X.live])]:
    if D.empty: continue
    print(f'\n== {lab}: {len(D)} snapshots, {D.g.nunique()} games')
    print('  US book: no bid or no ask in %.0f%% | width median %.3f, wider than 5c in %.0f%% (Kalshi median %.3f)'%((D.b.isna()|D.a.isna()).mean()*100, D.usw.median(), (D.usw>.05).mean()*100, D.kw.median()))
    print('  US quote beyond Kalshi (taker lead-lag):', {f'>={c}c':f'{(D.edge>=c/100).mean()*100:.1f}%' for c in [1,2,3,5]})
    print('  beats full US fee: %.1f%% | beats fee after the temporary API rebate: %.1f%% | avg edge when it beats full fee: %.3f'%((D.edge>D.fee_full).mean()*100,(D.edge>D.fee_api).mean()*100, (D.edge-D.fee_full)[D.edge>D.fee_full].mean() if (D.edge>D.fee_full).any() else 0))
    room=np.minimum(D.kmid-D.b.fillna(0), D.a.fillna(1)-D.kmid)
    print('  room to post 2c+ inside the US book on BOTH sides of Kalshi mid: %.0f%% of snapshots | on at least one side: %.0f%%'%((room>=.02).mean()*100, (np.maximum(D.kmid-D.b.fillna(0), D.a.fillna(1)-D.kmid)>=.03).mean()*100))
    if (D.edge>D.fee_full).any(): print(D[D.edge>D.fee_full].sort_values('edge',ascending=False)[['g','b','a','kb','ka','edge']].head(8).round(3).to_string(index=False))
X.to_pickle(sys.argv[1].replace('.jsonl','_x.pkl'))
