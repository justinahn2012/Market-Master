"""N27 analysis: copy big long-shot buys (<=40c, >=$5k) by new wallets on geopolitical events."""
import json, sys, numpy as np, pandas as pd
O = sys.argv[1] if len(sys.argv) > 1 else 'data/n27'
T = pd.DataFrame([json.loads(l) for l in open(f'{O}/trades.jsonl')]); T = T[T.get('marker').isna()] if 'marker' in T else T
W = json.load(open(f'{O}/wallets.json')); P = json.load(open(f'{O}/prior.json'))
T['first'] = T.w.map(W); T = T[T['first'].notna()]
T['age_d'] = (T.ts - T['first']) / 86400
T['prior'] = [P.get(f'{w}|{int(ts)}') for w, ts in zip(T.w, T.ts)]
T['won'] = T.won.astype(float)
rng = np.random.default_rng(27)
def ret(S, slip):
    px = np.minimum(S.price + slip, 0.99); return S.usd * (S.won / px - 1), S.usd   # $ profit copying with the same stake, and stake
def boot(S, slip):
    p, st = ret(S, slip); G = pd.DataFrame({'p': p, 's': st}).groupby(S.event).sum(); a, b = G.p.values, G.s.values
    r = [a[i].sum() / b[i].sum() for i in (rng.integers(0, len(a), len(a)) for _ in range(4000))]
    return a.sum() / b.sum(), np.percentile(r, 2.5), np.percentile(r, 97.5)
def unit(S, slip):   # equal stake per bet (not size-weighted), clustered by event
    px = np.minimum(S.price + slip, 0.99); v = S.won / px - 1; G = pd.DataFrame({'v': v, 'n': 1}).groupby(S.event).sum(); a, b = G.v.values, G.n.values
    r = [a[i].sum() / b[i].sum() for i in (rng.integers(0, len(a), len(a)) for _ in range(4000))]
    return a.sum() / b.sum(), np.percentile(r, 2.5), np.percentile(r, 97.5)
groups = {'NEW (<=7 days, <=3 prior trades)': T[(T.age_d <= 7) & (T.prior.fillna(99) <= 3)],
          'new-ish (<=7 days, any prior)': T[T.age_d <= 7],
          'OLD control (>90 days)': T[T.age_d > 90], 'all': T}
print('big long-shot buys', len(T), 'events', T.event.nunique(), 'wallets', T.w.nunique())
for k, S in groups.items():
    if len(S) < 10: print(k, len(S)); continue
    print(f'\n{k}: bets {len(S)}  events {S.event.nunique()}  wallets {S.w.nunique()}  $ {S.usd.sum():,.0f}  avg price {S.price.mean():.3f}  won {S.won.mean():.3f}')
    for slip in (0.0, 0.03):
        m, l, h = boot(S, slip); u, ul, uh = unit(S, slip)
        print(f'   copy at their price{" +3c" if slip else "    "}: $-weighted {m*100:+.0f}% [{l*100:+.0f},{h*100:+.0f}]   equal-stake {u*100:+.0f}% [{ul*100:+.0f},{uh*100:+.0f}]')
N = groups['NEW (<=7 days, <=3 prior trades)']
if len(N): print('\nlargest new-wallet bets:'); print(N.sort_values('usd', ascending=False).head(12)[['title', 'price', 'usd', 'won', 'age_d']].to_string(index=False))
