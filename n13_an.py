"""N13 analysis: are Kalshi NFL player-prop rungs priced right before kickoff? (see HYPOTHESES N13)"""
import sys, numpy as np, pandas as pd
F = sys.argv[1:] or ['data/n13/rungs.csv']
X = pd.concat([pd.read_csv(f) for f in F]).drop_duplicates('ticker')
X = X[(X.bid >= 0) & (X.ask <= 1) & (X.ask > X.bid)]
X['y'] = (X.result == 'yes').astype(float); X['mid'] = (X.bid + X.ask) / 2
X['code'] = X.event.str.split('-').str[1]
X['season'] = np.where(X.code.str[:2].eq('25') | X.code.str[:5].isin(['26JAN', '26FEB']), '2025', '2026')
X['stat'] = X.series.map({'KXNFLRECYDS': 'rec yds', 'KXNFLRSHYDS': 'rush yds', 'KXNFLPASSYDS': 'pass yds', 'KXNFLREC': 'receptions'})
fee = lambda p: 0.07 * p * (1 - p)
X['yes_pl'] = X.y - X.ask - fee(X.ask)            # buy yes at the ask
X['no_pl'] = (1 - X.y) - (1 - X.bid) - fee(1 - X.bid)   # buy no at 1 - bid
X = X[(X.ask - X.bid) <= 0.10]                       # skip empty books
# ladder position: each player's interpolated 50c threshold
def med(S):
    S = S.sort_values('thr'); t, m = S.thr.values.astype(float), S.mid.values
    for i in range(len(t) - 1):
        if m[i] >= .5 >= m[i + 1]: return t[i] + (t[i + 1] - t[i]) * (m[i] - .5) / max(m[i] - m[i + 1], 1e-9)
    return np.nan
M = X.groupby(['event', 'player']).apply(med).rename('median').reset_index()
X = X.merge(M, on=['event', 'player'], how='left')
X['pos'] = pd.cut(X.thr / X['median'], [0, .6, 1.4, 99], labels=['far below median', 'near median', 'far above median'])
rng = np.random.default_rng(13)
def boot(S, col, n=3000):
    G = S.groupby('code')[col].agg(['sum', 'count']); s, c = G['sum'].values, G['count'].values
    b = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(s), len(s)) for _ in range(n))]
    return s.sum() / c.sum(), np.percentile(b, 2.5), np.percentile(b, 97.5)
def table(S, by, label):
    print(f'\n{label}')
    for k, T in S.groupby(by, observed=True):
        if len(T) < 100: continue
        yp, yl, yh = boot(T, 'yes_pl'); npl, nl, nh = boot(T, 'no_pl')
        print(f'  {str(k):22s} rungs {len(T):6d} games {T.code.nunique():3d}  price {T.mid.mean():.3f} hit {T.y.mean():.3f}  buy yes {yp*100:+.1f}c [{yl*100:+.1f},{yh*100:+.1f}]  buy no {npl*100:+.1f}c [{nl*100:+.1f},{nh*100:+.1f}]')
print('rungs', len(X), 'games', X.code.nunique(), X.groupby('season').code.nunique().to_dict())
X['band'] = pd.cut(X.mid, [0, .10, .25, .40, .60, .75, .90, 1.0], labels=['<=10c', '10-25c', '25-40c', '40-60c', '60-75c', '75-90c', '>=90c'])
for season, S in X.groupby('season'):
    table(S, 'band', f'H13a price band, season {season}')
    table(S, 'pos', f'H13b ladder position, season {season}')
    table(S, 'stat', f'H13c stat type, season {season}')
X.to_csv(F[0].replace('.csv', '_scored.csv'), index=False)
