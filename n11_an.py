"""N11 analysis: ESPN in-game win probability vs Kalshi bid/ask (see docs/HYPOTHESES.md N11)."""
import bisect, glob, json, sys
from datetime import datetime
import numpy as np, pandas as pd
D = sys.argv[1] if len(sys.argv) > 1 else 'data/n11'
ALIAS = {'WSH': 'WAS', 'LAR': 'LA', 'JAX': 'JAC'}
rng = np.random.default_rng(7)
rows = []; skipped = {}
for f in sorted(glob.glob(f'{D}/*.json')):
    g = json.load(open(f)); e = g.get('espn')
    if not e or not g['bars'] or not e['wp']:
        skipped['no data'] = skipped.get('no data', 0) + 1; continue
    side = g['ticker'].split('-')[-1]
    is_home = side in (e['home'], ALIAS.get(e['home'], e['home']))
    hw = (g['result'] == 'yes') == is_home
    wp = dict(e['wp'])
    pl = [(pid, datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp()) for pid, w in e['plays'] if w]
    bt = [b[0] for b in g['bars']]
    for i in range(len(pl) - 1):
        pid, _ = pl[i]; tn = pl[i + 1][1]
        if pid not in wp: continue
        j = bisect.bisect_right(bt, tn) - 1
        if j < 0 or tn - bt[j] > 120: continue
        _, bid, ask, vol = g['bars'][j]
        if not (0 < bid < ask <= 1) or ask - bid > 0.10: continue
        hb, ha = (bid, ask) if is_home else (1 - ask, 1 - bid)
        # market 5 min later, and ESPN 5 min later, for H11c
        j5 = bisect.bisect_right(bt, tn + 300) - 1
        b5, a5 = g['bars'][j5][1], g['bars'][j5][2]
        m5 = ((b5 + a5) / 2) if is_home else 1 - (b5 + a5) / 2
        k5 = next((wp.get(pl[k][0]) for k in range(i + 1, len(pl)) if pl[k][1] >= tn + 300 and pl[k][0] in wp), None)
        rows.append(dict(game=g['event'], st=e.get('season_type'), t=tn, espn=float(wp[pid]), bid=hb, ask=ha, mid=(hb + ha) / 2,
                         y=float(hw), m5=m5, e5=k5))
X = pd.DataFrame(rows)
print('skipped', skipped)
print('games', X.game.nunique(), 'moments', len(X), 'season types', X.groupby('st').game.nunique().to_dict())
X = X[X.st != 1]   # drop preseason (pre-registered population is real games)
print('without preseason: games', X.game.nunique(), 'moments', len(X))


def boot(v, n=4000):
    v = np.asarray(v); m = [v[rng.integers(0, len(v), len(v))].mean() for _ in range(n)]
    return v.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)


# H11a: Brier, game-weighted
X['be'] = (X.espn - X.y) ** 2; X['bm'] = (X.mid - X.y) ** 2
G = X.groupby('game')[['be', 'bm']].mean()
d = G.be - G.bm
print('\nH11a Brier ESPN %.4f  Kalshi %.4f' % (G.be.mean(), G.bm.mean()))
print('  ESPN minus Kalshi: %.4f  95%% CI [%.4f, %.4f]  (negative = ESPN better)' % boot(d))
for lo, hi in ((0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.01)):
    S = X[(X.mid >= lo) & (X.mid < hi)]
    print('  mid %.1f-%.1f  n=%d  outcome %.3f  mid %.3f  espn %.3f' % (lo, hi, len(S), S.y.mean(), S.mid.mean(), S.espn.mean()))

# H11b: first disagreement per game, buy ESPN's side at the ask + fee, hold to settlement
fee = lambda p: 0.07 * p * (1 - p)
print('\nH11b first disagreement per game, bought at the Kalshi ask + fee')
for thr in (.05, .08, .10):
    P = []
    for gm, S in X.sort_values('t').groupby('game'):
        S = S[(S.espn - S.mid).abs() >= thr]
        S = S[(S.mid > .03) & (S.mid < .97)]
        if S.empty: continue
        r = S.iloc[0]
        if r.espn > r.mid: px = r.ask; P.append(r.y - px - fee(px))
        else: px = 1 - r.bid; P.append((1 - r.y) - px - fee(px))
    if P: print('  gap>=%.0fc: games %d  profit/contract %.3f  95%% CI [%.3f, %.3f]' % ((thr * 100, len(P)) + boot(P)))

# H11c: who moves toward whom over the next 5 minutes
C = X.dropna(subset=['e5'])
C = C[(C.espn - C.mid).abs() >= .05].copy()
s = np.sign(C.espn - C.mid)
C['mkt_toward'] = (C.m5 - C.mid) * s          # market moving toward ESPN
C['espn_toward'] = (C.mid - C.espn) * 0 + (C.espn - C.e5) * s   # ESPN moving toward market
GG = C.groupby('game')[['mkt_toward', 'espn_toward']].mean()
print('\nH11c moments with gap>=5c: %d in %d games' % (len(C), len(GG)))
print('  market moves toward ESPN (5 min): %.4f  CI [%.4f, %.4f]' % boot(GG.mkt_toward))
print('  ESPN moves toward market (5 min): %.4f  CI [%.4f, %.4f]' % boot(GG.espn_toward))
X.to_csv(f'{D}_moments.csv', index=False)
