"""N12: buy a team the first time its in-game Kalshi mid enters a band; hold to settlement."""
import sys, numpy as np, pandas as pd
X = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else 'data/n11_moments.csv')
X = X[X.st != 1].sort_values(['game', 't'])
rng = np.random.default_rng(11)
fee = lambda p: 0.07 * p * (1 - p)
# both teams' view: home as given, away as mirror
A = X.copy(); A['bid'], A['ask'], A['mid'], A['y'] = 1 - X.ask, 1 - X.bid, 1 - X.mid, 1 - X.y; A['game'] = X.game + ':away'
B = X.copy(); B['game'] = X.game + ':home'
T = pd.concat([B, A])
def boot_ratio(num, den, n=4000):
    num, den = np.asarray(num), np.asarray(den)
    m = []
    for _ in range(n):
        i = rng.integers(0, len(num), len(num)); m.append(num[i].sum() / den[i].sum())
    return num.sum() / den.sum(), np.percentile(m, 2.5), np.percentile(m, 97.5)
def boot(v, n=4000):
    v = np.asarray(v); m = [v[rng.integers(0, len(v), len(v))].mean() for _ in range(n)]
    return v.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)
for lo, hi in ((.05, .15), (.15, .30), (.30, .45), (.55, .70), (.70, .85), (.85, .95)):
    S = T[(T.mid >= lo) & (T.mid < hi)].groupby('game').first()
    S = S[(S.ask - S.bid) <= .05]
    S['g'] = S.index.str.split(':').str[0]
    pr = S.y - S.ask - fee(S.ask)
    G = pd.DataFrame(dict(p=pr, c=1.0)).groupby(S.g).sum()   # profit and contracts per game; never average within a game first
    print('band %2.0f-%2.0fc  games %d trades %d  avg price %.3f  won %.3f  profit/contract %+.3f  95%% CI [%+.3f, %+.3f]' % ((lo * 100, hi * 100, len(G), len(S), S.ask.mean(), S.y.mean()) + boot_ratio(G.p, G.c)))
