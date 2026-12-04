"""N13d: profit of a resting seller of "yes" (over) on Kalshi NFL prop rungs, using real pregame fills.
A trade whose taker bought yes filled a resting seller of yes at that price; adverse selection is in the data."""
import sys, numpy as np, pandas as pd
T = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else 'out/n13/trades_2026.csv')
T['ts'] = pd.to_datetime(T.ts, utc=True).astype('int64') // 10**9
T = T[T.ts < T.kickoff]                                  # pregame only
T['y'] = (T.result == 'yes').astype(float); T['p'] = T.yes_price.astype(float); T['n'] = T['count'].astype(float)
T['code'] = T.event.str.split('-').str[1]
mf = lambda p: 0.0175 * p * (1 - p)
T['band'] = pd.cut(T.p, [0, .10, .25, .40, .60, .75, .90, 1.0], labels=['<=10c', '10-25c', '25-40c', '40-60c', '60-75c', '75-90c', '>=90c'])
rng = np.random.default_rng(17)
def boot(S, col):
    G = (S[col] * S.n).groupby(S.code).sum().to_frame('s').join(S.n.groupby(S.code).sum().rename('c'))
    s, c = G.s.values, G.c.values
    b = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(s), len(s)) for _ in range(3000))]
    return s.sum() / c.sum(), np.percentile(b, 2.5), np.percentile(b, 97.5)
print('pregame trades', len(T), 'contracts %.0f' % T.n.sum(), 'games', T.code.nunique(), 'rungs', T.ticker.nunique())
for side, S0 in (('resting SELLER of yes (filled by yes-buying takers)', T[T.taker_side == 'yes']), ('resting BUYER of yes, control (filled by no-buying takers)', T[T.taker_side == 'no'])):
    sg = 1 if 'SELLER' in side else -1
    S = S0.copy(); S['pl0'] = sg * (S.p - S.y); S['pl'] = S.pl0 - mf(S.p)
    print('\n' + side)
    for k, G in list(S.groupby('band', observed=True)) + [('all 40c+', S[S.p >= .40]), ('all', S)]:
        if G.n.sum() < 500: continue
        a, lo, hi = boot(G, 'pl'); a0, _, _ = boot(G, 'pl0')
        print(f'  {str(k):9s} fills {len(G):6d} contracts {G.n.sum():9.0f} games {G.code.nunique():3d}  avg price {np.average(G.p, weights=G.n):.3f} hit {np.average(G.y, weights=G.n):.3f}  profit/contract {a*100:+.2f}c [{lo*100:+.2f},{hi*100:+.2f}]  (no fee {a0*100:+.2f}c)')
