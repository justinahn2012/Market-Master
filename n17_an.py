"""N17: last 10 minutes of real time before the final play; sell longshots (buy the leader) vs buy longshots."""
import glob, json, sys, numpy as np
from datetime import datetime
fee = lambda p: 0.07 * p * (1 - p)
ALIAS = {'WSH': 'WAS', 'LAR': 'LA', 'JAX': 'JAC'}
L, S = [], []; rng = np.random.default_rng(17)
CLK = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else None
MAXSEC = int(sys.argv[3]) if len(sys.argv) > 3 else 300
def secs(c):
    try: m, s_ = c.split(':'); return int(m) * 60 + int(s_)
    except Exception: return None
for f in glob.glob(f'{sys.argv[1]}/*.json'):
    g = json.load(open(f)); e = g.get('espn')
    if not e or not g['bars'] or e.get('season_type') == 1: continue
    w = [datetime.fromisoformat(p[1].replace('Z', '+00:00')).timestamp() for p in e['plays'] if p[1]]
    if not w: continue
    end = max(w); y = 1.0 if g['result'] == 'yes' else 0.0
    P = sorted((datetime.fromisoformat(x[0].replace('Z', '+00:00')).timestamp(), x[1], secs(x[2])) for x in (CLK or {}).get(g['event'], []) if x[0] and x[1])
    import bisect
    pt = [x[0] for x in P]
    for t, b, a, v in g['bars']:
        if CLK is not None:
            i = bisect.bisect_right(pt, t) - 1          # latest play that had started by time t (known in real time)
            if i < 0: continue
            _, per, sec = P[i]
            if not (per == 4 and sec is not None and sec <= MAXSEC): continue
        elif not (end - 600 <= t <= end): continue
        if not (0 < b < a < 1) or a - b > 0.05: continue
        m = (b + a) / 2
        if 0.03 <= m <= 0.15:   # yes side is the longshot
            L.append(y - a - fee(a)); S.append((1 - y) - (1 - b) - fee(1 - b)); break
        if 0.85 <= m <= 0.97:   # no side is the longshot
            L.append((1 - y) - (1 - b) - fee(1 - b)); S.append(y - a - fee(a)); break
def boot(v):
    v = np.asarray(v); bs = [v[rng.integers(0, len(v), len(v))].mean() for _ in range(4000)]
    return v.mean(), np.percentile(bs, 2.5), np.percentile(bs, 97.5)
for name, v in (('sell longshot (buy leader at ask)', S), ('buy longshot at ask (control)', L)):
    m, lo, hi = boot(v); print(f'N17 {name}: games {len(v)}  {m*100:+.2f}c [{lo*100:+.2f}, {hi*100:+.2f}]  won {np.mean(np.array(v) > 0):.0%}')
