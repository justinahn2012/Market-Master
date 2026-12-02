#!/usr/bin/env python3
"""Analyze a recorder .jsonl: cross-exchange gaps (after fees), how long they last, which exchange moves first."""
import json, sys, numpy as np, pandas as pd
FEE = {'intl': 0.05, 'kalshi': 0.07, 'us': 0.11}

def load(path):
    rows = [json.loads(l) for l in open(path)]
    q = pd.DataFrame([r for r in rows if r['v'] in ('intl', 'kalshi', 'us') and r.get('k', 'ml') == 'ml'])   # moneylines; rungs: analyze_rungs.py
    sc = pd.DataFrame([r for r in rows if r['v'] == 'score'])
    return q, sc

def grid(q, a='intl', b='kalshi', max_stale=3.0):
    out = []
    for g, d in q.groupby('g'):
        A = d[d.v == a].sort_values('t'); B = d[d.v == b].sort_values('t')
        if A.empty or B.empty: continue
        t = np.arange(np.ceil(max(A.t.min(), B.t.min())), min(A.t.max(), B.t.max()), 1.0)
        G = pd.DataFrame({'t': t})
        for nm, X in [(a, A), (b, B)]:
            X = X[['t', 'b', 'a', 'bs', 'as']].rename(columns={'t': f't_{nm}', 'b': f'b_{nm}', 'a': f'a_{nm}', 'bs': f'bs_{nm}', 'as': f'as_{nm}'})
            G = pd.merge_asof(G, X, left_on='t', right_on=f't_{nm}', direction='backward')
        G = G[(G.t - G[f't_{a}'] <= max_stale) & (G.t - G[f't_{b}'] <= max_stale)].dropna(subset=[f'b_{a}', f'a_{a}', f'b_{b}', f'a_{b}'])
        G['g'] = g; out.append(G)
    return pd.concat(out) if out else pd.DataFrame()

def gaps(G, a='intl', b='kalshi'):
    fa, fb = FEE[a], FEE[b]
    G = G.copy()
    G['mid_a'] = (G[f'b_{a}'] + G[f'a_{a}']) / 2; G['mid_b'] = (G[f'b_{b}'] + G[f'a_{b}']) / 2
    # buy on a at its ask, sell on b at its bid (= buy NO on b)
    g1 = G[f'b_{b}'] - G[f'a_{a}']; n1 = g1 - fa * G[f'a_{a}'] * (1 - G[f'a_{a}']) - fb * G[f'b_{b}'] * (1 - G[f'b_{b}'])
    g2 = G[f'b_{a}'] - G[f'a_{b}']; n2 = g2 - fb * G[f'a_{b}'] * (1 - G[f'a_{b}']) - fa * G[f'b_{a}'] * (1 - G[f'b_{a}'])
    G['gross'] = np.maximum(g1, g2); G['net'] = np.maximum(n1, n2)
    G['dir'] = np.where(n1 >= n2, f'buy {a}', f'buy {b}')
    G['size'] = np.where(n1 >= n2, np.minimum(G[f'as_{a}'], G[f'bs_{b}']), np.minimum(G[f'bs_{a}'], G[f'as_{b}']))
    return G

def episodes(G, col='net', thr=0.0):
    eps = []
    for g, d in G.sort_values('t').groupby('g'):
        on = (d[col] > thr).values; t = d.t.values
        i = 0
        while i < len(d):
            if on[i]:
                j = i
                while j + 1 < len(d) and on[j + 1] and t[j + 1] - t[j] <= 2.5: j += 1
                seg = d.iloc[i:j + 1]
                eps.append(dict(g=g, start=t[i], secs=t[j] - t[i] + 1, peak=seg[col].max(), mean=seg[col].mean(), size=seg['size'].min(), price=seg.mid_a.mean(), dir=seg.dir.iloc[0]))
                i = j + 1
            else: i += 1
    return pd.DataFrame(eps)

def leadlag(G, a='intl', b='kalshi', jump=0.03, win=20):
    """for each jump of >=`jump` in the cross-exchange consensus, when did each exchange first get most of the way there?"""
    res = []
    for g, d in G.sort_values('t').groupby('g'):
        d = d.set_index('t'); ma, mb = d.mid_a, d.mid_b
        cons = (ma + mb) / 2
        chg = cons.shift(-win) - cons.shift(1)
        idx = chg[chg.abs() >= jump].index; last = -1e18
        for t0 in idx:
            if t0 - last < win * 2: continue
            last = t0
            seg = d.loc[t0 - 1:t0 + win]
            if len(seg) < win * 0.7: continue
            base = cons.loc[:t0 - 1].iloc[-1] if len(cons.loc[:t0 - 1]) else np.nan; tgt = base + chg.loc[t0]
            half = base + 0.5 * (tgt - base); s = np.sign(tgt - base)
            ta = seg.index[(s * (seg.mid_a - half) >= 0).values]; tb = seg.index[(s * (seg.mid_b - half) >= 0).values]
            if len(ta) and len(tb): res.append(dict(g=g, t=t0, move=chg.loc[t0], lead=tb[0] - ta[0]))   # >0 => a moved first
    return pd.DataFrame(res)

if __name__ == '__main__':
    q, sc = load(sys.argv[1])
    live = set(sc[sc.st == 'in'].g) if len(sc) else set()
    print('quotes', q.v.value_counts().to_dict(), '| games', q.g.nunique(), '| hours', round((q.t.max() - q.t.min()) / 3600, 2), '| games seen live', sorted(live))
    G0 = grid(q)
    if G0.empty:
        print('no overlapping quotes from two exchanges - nothing to analyze'); sys.exit(0)
    G = gaps(G0)
    if len(sc):
        s2 = sc[['t', 'g', 'st', 'p', 'c', 'as', 'hs']].rename(columns={'as': 'away_pts', 'hs': 'home_pts'}).sort_values('t')
        G = pd.merge_asof(G.sort_values('t'), s2, on='t', by='g', direction='backward')
    else: G['st'] = 'na'
    for lab, D in [('LIVE play', G[G.st == 'in']), ('pregame', G[G.st == 'pre'])]:
        if D.empty: continue
        n = len(D)
        print(f'\n== {lab}: Polymarket intl vs Kalshi, {n} game-seconds across {D.g.nunique()} games')
        print('  book width: intl median %.3f, Kalshi median %.3f | abs mid diff mean %.4f p95 %.3f' % ((D.a_intl - D.b_intl).median(), (D.a_kalshi - D.b_kalshi).median(), (D.mid_a - D.mid_b).abs().mean(), (D.mid_a - D.mid_b).abs().quantile(.95)))
        print('  crossed (one bid above the other ask):', {f'>={c}c': f'{(D.gross >= c / 100).mean() * 100:.2f}%' for c in [0.5, 1, 2, 3, 5]})
        print('  profitable after both taker fees: %.3f%% of seconds' % ((D.net > 0).mean() * 100))
        E = episodes(D)
        if len(E):
            hrs = n / 3600
            print('  episodes: %d (%.1f per game-hour) | duration median %.0fs, p75 %.0fs, max %.0fs | lasting >=3s: %d, >=5s: %d, >=10s: %d' % (len(E), len(E) / hrs, E.secs.median(), E.secs.quantile(.75), E.secs.max(), (E.secs >= 3).sum(), (E.secs >= 5).sum(), (E.secs >= 10).sum()))
            E['usd'] = np.minimum(E['size'], 1000) * E['mean']
            print('  net edge per share: median %.3f, mean %.3f | size at top median %.0f | $ if you got 1,000 shares of every episode >=3s: %.0f (%.0f per game-hour)' % (E['mean'].median(), E['mean'].mean(), E['size'].median(), E[E.secs >= 3].usd.sum(), E[E.secs >= 3].usd.sum() / hrs))
            print('  direction:', E.dir.value_counts().to_dict())
            print(E.sort_values('secs', ascending=False).head(6).round(3).to_string(index=False))
        L = leadlag(D)
        if len(L): print('  lead-lag on %d moves of 3c+: Polymarket first by >=1s in %.0f%%, Kalshi first by >=1s in %.0f%%, same second %.0f%% | median lead %.1fs' % (len(L), (L.lead >= 1).mean() * 100, (L.lead <= -1).mean() * 100, (L.lead.abs() < 1).mean() * 100, L.lead.median()))
    # ---- Polymarket US (public snapshots are cached up to 30s; keep only the ones that were fresh when received)
    us = q[(q.v == 'us') & (q.get('age', pd.Series(99, index=q.index)).fillna(99) <= 3)].copy()
    if len(us):
        us['t'] = (us.t - us.age).round(); us = us.dropna(subset=['b', 'a']).sort_values('t')
        X = pd.merge_asof(us[['t', 'g', 'b', 'a']].rename(columns={'b': 'b_us', 'a': 'a_us'}), G.sort_values('t')[['t', 'g', 'b_intl', 'a_intl', 'b_kalshi', 'a_kalshi', 'st']], on='t', by='g', direction='nearest', tolerance=2)
        X = X.dropna(subset=['b_intl', 'b_kalshi'])
        X['ref_bid'] = np.minimum(X.b_intl, X.b_kalshi); X['ref_ask'] = np.maximum(X.a_intl, X.a_kalshi)
        X['ref_mid'] = (X.b_intl + X.a_intl + X.b_kalshi + X.a_kalshi) / 4; X['us_mid'] = (X.b_us + X.a_us) / 2
        X['fee'] = FEE['us'] * X.us_mid * (1 - X.us_mid)
        # one-leg "lead-lag" trade: US ask below BOTH other exchanges' bids (or US bid above both asks), beyond the US taker fee
        X['edge'] = np.maximum(np.minimum(X.b_intl, X.b_kalshi) - X.a_us, X.b_us - np.maximum(X.a_intl, X.a_kalshi))
        for lab, D in [('LIVE play', X[X.st == 'in']), ('pregame', X[X.st == 'pre'])]:
            if D.empty: continue
            print(f'\n== {lab}: Polymarket US fresh snapshots vs the other two, {len(D)} snapshots across {D.g.nunique()} games')
            print('  US book width median %.3f (others %.3f) | US mid minus others: mean %+.4f, mean abs %.4f, p95 abs %.3f' % ((D.a_us - D.b_us).median(), (D.a_intl - D.b_intl).median(), (D.us_mid - D.ref_mid).mean(), (D.us_mid - D.ref_mid).abs().mean(), (D.us_mid - D.ref_mid).abs().quantile(.95)))
            print('  US quote beyond both other exchanges:', {f'>={c}c': f'{(D.edge >= c / 100).mean() * 100:.1f}%' for c in [0.5, 1, 2, 3]}, '| beyond them by more than the US taker fee: %.1f%% of snapshots' % ((D.edge > D.fee).mean() * 100))
        X.to_pickle(sys.argv[1].replace('.jsonl', '_us.pkl'))
    # ---- one-line summary for the dashboard
    import os
    D = G[G.st == 'in']
    if len(D):
        E = episodes(D); L = leadlag(D)
        rec = dict(name=os.path.basename(sys.argv[1]).replace('.jsonl', ''), hours=round(len(D) / 3600, 2), games=int(D.g.nunique()),
                   mean_abs_gap=round(float((D.mid_a - D.mid_b).abs().mean()), 4), crossed_1c=round(float((D.gross >= .01).mean()), 4), crossed_2c=round(float((D.gross >= .02).mean()), 4),
                   net_pos=round(float((D.net > 0).mean()), 5), episodes=int(len(E)), longest=int(E.secs.max()) if len(E) else 0,
                   moves=int(len(L)), poly_first=round(float((L.lead >= 1).mean()), 3) if len(L) else None, kalshi_first=round(float((L.lead <= -1).mean()), 3) if len(L) else None)
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'out', 'live_summary.json')
        js = json.load(open(p)) if os.path.exists(p) else dict(sessions=[])
        js['sessions'] = [x for x in js['sessions'] if x['name'] != rec['name']] + [rec]
        json.dump(js, open(p, 'w'))
    G.to_pickle(sys.argv[1].replace('.jsonl', '_grid.pkl'))
