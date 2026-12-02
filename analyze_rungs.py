#!/usr/bin/env python3
"""Spread and total rungs in a recording: how Polymarket US quotes compare with Kalshi and Polymarket (international),
live vs pregame, and how much room a resting order would have.  usage: analyze_rungs.py rec/<file>.jsonl"""
import json, sys, numpy as np, pandas as pd

def main(path):
    rows = [json.loads(l) for l in open(path)]
    q = pd.DataFrame([r for r in rows if r['v'] in ('intl', 'kalshi', 'us') and r.get('k', 'ml') != 'ml'])
    sc = pd.DataFrame([r for r in rows if r['v'] == 'score'])
    if q.empty: print('no spread/total rungs recorded'); return
    q = q.dropna(subset=['b', 'a'])
    us = q[(q.v == 'us') & (q.age.fillna(99) <= 3)].copy(); us['t'] = (us.t - us.age).round()
    ref = q[q.v != 'us'].copy(); ref['t'] = ref.t.round()
    R = ref.groupby(['g', 'k', 't']).agg(rb=('b', 'max'), ra=('a', 'min'), rmid=('b', lambda x: np.nan)).reset_index()
    R['rmid'] = ref.assign(m=(ref.b + ref.a) / 2).groupby(['g', 'k', 't']).m.mean().values
    tight = ref.assign(w=ref.a - ref.b).groupby(['g', 'k', 't']).w.min().values
    R['ref_w'] = tight
    X = pd.merge_asof(us.sort_values('t')[['t', 'g', 'k', 'b', 'a']], R.sort_values('t'), on='t', by=['g', 'k'], direction='nearest', tolerance=3).dropna(subset=['rmid'])
    X = X[X.ref_w <= 0.02]
    if len(sc):
        s2 = sc[['t', 'g', 'st']].sort_values('t'); X = pd.merge_asof(X.sort_values('t'), s2, on='t', by='g', direction='backward')
    else: X['st'] = 'pre'
    X['st'] = X.st.fillna('pre')
    X['w'] = X.a - X.b; X['fee'] = 0.11 * X.rmid * (1 - X.rmid)
    X['take_gap'] = np.maximum(X.rb - X.a, X.b - X.ra)                  # US quote beyond the best other-exchange quote
    X['room'] = np.maximum(X.rmid - X.b, X.a - X.rmid)                # distance from reference mid to the US quote on the wider side
    for lab, D in [('LIVE', X[X.st == 'in']), ('pregame', X[X.st == 'pre'])]:
        if D.empty: continue
        print(f'== {lab}: {len(D)} fresh US snapshots, {D.g.nunique()} games, {D.groupby(["g","k"]).ngroups} rungs (reference book <= 2c wide)')
        print('  US width median %.3f; wider than 3c in %.0f%% | US mid minus reference: mean %+.4f, mean abs %.4f' % (D.w.median(), (D.w > .03).mean() * 100, ((D.b + D.a) / 2 - D.rmid).mean(), ((D.b + D.a) / 2 - D.rmid).abs().mean()))
        print('  US quote beyond the other exchanges by more than the US fee: %.2f%%' % ((D.take_gap > D.fee).mean() * 100))
        print('  room to rest an order 1.5c+ from reference mid, one side: %.0f%%; 2.5c+: %.0f%%' % ((D.room >= .015).mean() * 100, (D.room >= .025).mean() * 100))
        print(D.assign(fam=D.k.str[:3]).groupby('fam').agg(n=('w', 'size'), width=('w', 'median'), room15=('room', lambda r: (r >= .015).mean())).round(3).to_string())

if __name__ == '__main__':
    main(sys.argv[1])
