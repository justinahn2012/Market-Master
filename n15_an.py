"""N15: profit of the seller of "yes" on Kalshi combo (parlay) trades; buyer loss per $."""
import sys, numpy as np, pandas as pd
T = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else 'out/research/n15.csv')
T = T[T.yes_price.notna() & T['count'].notna()]
T['y'] = (T.result == 'yes').astype(float); T['p'] = T.yes_price.astype(float); T['n'] = T['count'].astype(float)
T['day'] = T.close_time.str[:10]
T['legbin'] = pd.cut(T.legs, [0, 2, 4, 7, 99], labels=['2 legs', '3-4 legs', '5-7 legs', '8+ legs'])
fee = lambda p: 0.07 * p * (1 - p)
rng = np.random.default_rng(15)
def boot(S, num, den):
    G = pd.DataFrame({'a': num, 'b': den}).groupby(S.day).sum(); a, b = G.a.values, G.b.values
    r = [a[i].sum() / b[i].sum() for i in (rng.integers(0, len(a), len(a)) for _ in range(3000))]
    return a.sum() / b.sum(), np.percentile(r, 2.5), np.percentile(r, 97.5)
B = T[T.taker_side == 'yes']   # requester bought yes; quoter sold yes
print('trades', len(T), 'buyer-initiated', len(B), 'markets', T.ticker.nunique(), 'days', T.day.nunique())
def row(name, S):
    if S.n.sum() < 2000 or S.day.nunique() < 10: return
    sp, lo, hi = boot(S, (S.p - S.y) * S.n, S.n)                         # seller profit per contract, before fees
    bl, blo, bhi = boot(S, (S.y - S.p - fee(S.p)) * S.n, S.p * S.n)       # buyer return per $ staked, after taker fee
    print(f'  {name:22s} trades {len(S):5d} contracts {S.n.sum():9.0f} days {S.day.nunique():3d}  avg price {np.average(S.p, weights=S.n):.3f} hit {np.average(S.y, weights=S.n):.3f}'
          f'  seller {sp*100:+.2f}c/contract [{lo*100:+.2f},{hi*100:+.2f}]  buyer per $ {bl*100:+.1f}% [{blo*100:+.1f},{bhi*100:+.1f}]')
print('\nBy series'); [row(k, S) for k, S in B.groupby('series')]
print('\nBy legs'); [row(str(k), S) for k, S in B.groupby('legbin', observed=True)]
print('\nBy price'); [row(str(k), S) for k, S in B.groupby(pd.cut(B.p, [0, .05, .15, .35, .65, 1]), observed=True)]
row('ALL', B)
