"""N14 analysis: pregame line movement on Kalshi NFL moneylines (see HYPOTHESES N14)."""
import json, sys, numpy as np
D = json.load(open(sys.argv[1] if len(sys.argv) > 1 else 'data/n14.json'))
fee = lambda p: 0.07 * p * (1 - p)
rng = np.random.default_rng(14)
def boot(v):
    v = np.asarray(v); b = [v[rng.integers(0, len(v), len(v))].mean() for _ in range(4000)]
    return v.mean(), np.percentile(b, 2.5), np.percentile(b, 97.5)
def at(bars, t):
    ok = [b for b in bars if b[0] <= t]
    return ok[-1] if ok else None
A, Ah, B, C, C10, moves = [], [], [], [], [], []
for ev, g in D.items():
    if g['result'] not in ('yes', 'no'): continue
    y = 1.0 if g['result'] == 'yes' else 0.0; k0 = g['kickoff']
    bars = [b for b in g['bars'] if 0 < b[1] < b[2] < 1 and b[2] - b[1] <= 0.05]
    if len(bars) < 24: continue
    mid = lambda b: (b[1] + b[2]) / 2
    close = at(bars, k0); b72, b24, b3 = at(bars, k0 - 72 * 3600), at(bars, k0 - 24 * 3600), at(bars, k0 - 3 * 3600)
    first = bars[0]
    if not close or k0 - close[0] > 2 * 3600: continue
    buy = lambda b, d: b[2] if d > 0 else 1 - b[1]        # price to buy the side in direction d
    sell = lambda b, d: b[1] if d > 0 else 1 - b[2]
    win = lambda d: y if d > 0 else 1 - y
    if b72 and b24 and b24[0] > b72[0]:
        m1, m2 = mid(b24) - mid(b72), mid(close) - mid(b24); moves.append((m1, m2))
        if abs(m1) >= 0.03:
            d = np.sign(m1); e, x = buy(b24, d), sell(close, d)
            A.append(x - e - fee(e) - fee(x)); Ah.append(win(d) - e - fee(e))
    if b3:
        m = mid(close) - mid(b3)
        if abs(m) >= 0.03:
            d = np.sign(m); e = buy(close, d); B.append(win(d) - e - fee(e))
    m = mid(close) - mid(first)
    if abs(m) >= 0.05:
        d = -np.sign(m); e = buy(close, d); C.append(win(d) - e - fee(e))
    if abs(m) >= 0.10:
        d = -np.sign(m); e = buy(close, d); C10.append(win(d) - e - fee(e))
M = np.array(moves)
print('games with 72h/24h prices', len(M), ' corr(move T-72..T-24, move T-24..close) %.3f' % np.corrcoef(M[:, 0], M[:, 1])[0, 1])
for name, v in (('H14a momentum, exit at close', A), ('H14a momentum, hold to result', Ah), ('H14b late steam (last 3h >=3c), follow at close', B),
                ('H14c fade total move >=5c at close', C), ('H14c fade total move >=10c at close (extra cut)', C10)):
    if len(v) >= 10:
        m, lo, hi = boot(v); print(f'{name:52s} games {len(v):3d}  {m*100:+.2f}c  [{lo*100:+.2f}, {hi*100:+.2f}]  won {np.mean(np.array(v) > 0):.0%}')
