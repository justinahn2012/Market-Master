#!/usr/bin/env python3
"""N1 coherence check: is there a portfolio of Polymarket US quotes on one game that wins in every plausible outcome?

Scenario book: every past NFL game since 2015 (both orientations), by quarter. Each market's payoff in each scenario is exact
(it depends only on the scores). A linear programme picks buys (at the ask) and sells (at the bid), net of the taker fee,
to maximise the WORST payoff across scenarios, with total units capped at 1.
  worst > 0   -> near-arbitrage over everything that has happened in ten seasons
  else        -> best expected value under the game's market-matched weights, at a worst case no lower than -1c, as a second check
Overtime: second-half and team-total markets include it, quarter markets do not (matches History).
Writes out/coherence.json.  Read-only.
"""
import json, os, time
import numpy as np, pandas as pd
from scipy.optimize import linprog
import scan_nfl, derivs

HERE = os.path.dirname(os.path.abspath(__file__))


def hits(H, row):
    """0/1 payoff of the YES side of a rung in every scenario (away team = 'us' side of History)"""
    u, v = H.us, H.them
    if row['src'] == 'full':
        am = u['fg'] - v['fg']; tot = u['fg'] + v['fg']
        if row['kind'] == 'total': return (tot >= row['k']).astype(float)
        if row['kind'] == 'win': return ((am > 0) if row['side'] == 'away' else (am < 0)).astype(float)
        return ((am >= row['k']) if row['side'] == 'away' else (-am >= row['k'])).astype(float)
    a, b = u[row['period']], v[row['period']]
    return {'margin_gt': (a - b) > row['x'], 'total_gt': (a + b) > row['x'], 'away_gt': a > row['x'], 'home_gt': b > row['x'],
            'away_win': a > b, 'home_win': b > a, 'draw': a == b}[row['what']].astype(float)


def solve(Hm, bid, ask, fee, w=None, floor=None):
    """Hm: scenarios x rungs (0/1). Variables: buy_i, sell_i >= 0, t. Max t s.t. payoff_s >= t; sum <= 1.
    With w and floor: maximise expected payoff under w s.t. payoff_s >= floor."""
    S, N = Hm.shape
    buy_ok = ~np.isnan(ask); sell_ok = ~np.isnan(bid)
    ca = np.where(buy_ok, ask + fee * ask * (1 - ask), 0)            # cost per unit bought
    cb = np.where(sell_ok, bid - fee * bid * (1 - bid), 0)           # cash per unit sold
    Pb = Hm - ca; Ps = cb - Hm                                       # per-unit payoff by scenario
    bounds = [(0, 1 if buy_ok[i] else 0) for i in range(N)] + [(0, 1 if sell_ok[i] else 0) for i in range(N)]
    if w is None:
        c = np.r_[np.zeros(2 * N), -1.0]
        A = np.c_[-Pb, -Ps, np.ones(S)]; bnd = np.zeros(S)
        A = np.r_[A, [np.r_[np.ones(2 * N), 0]]]; bnd = np.r_[bnd, 1]
        r = linprog(c, A_ub=A, b_ub=bnd, bounds=bounds + [(-1, 1)], method='highs')
        return r.x[:N], r.x[N:2 * N], r.x[-1]
    ev = np.r_[w @ Pb, w @ Ps]
    A = np.c_[-Pb, -Ps]; bnd = -floor * np.ones(S)
    A = np.r_[A, [np.ones(2 * N)]]; bnd = np.r_[bnd, 1]
    r = linprog(-ev, A_ub=A, b_ub=bnd, bounds=bounds, method='highs')
    x = r.x; pay = Pb @ x[:N] + Ps @ x[N:]
    return x[:N], x[N:], float(pay.min()), float(w @ pay)


def run(scan_rows=None, D=None, info=None):
    js = json.load(open(os.path.join(HERE, 'out', 'nfl_scan.json')))
    O = pd.DataFrame(scan_rows if scan_rows is not None else js['rows'])
    if D is None:
        D, _, info = derivs.run(scan=(O, js['fits']))
    H = derivs.History()
    out = []
    for game in sorted(set(O.game) & set(D.game)):
        R = []
        for r in O[O.game == game].to_dict('records'):
            R.append(dict(src='full', kind=r['kind'], side=r['side'], k=r['k'], label=f"{r['kind']} {r['side']} {r['k']}", bid=r['bid'], ask=r['ask'], fee=r['fee']))
        for r in D[D.game == game].to_dict('records'):    # 2h includes OT, quarters exclude it; History matches both
            R.append(dict(src='deriv', period=r['period'], what=r['what'], x=r['x'], label=r['label'], bid=r['bid'], ask=r['ask'], fee=r['fee']))
        R = [r for r in R if not (pd.isna(r['bid']) and pd.isna(r['ask']))]
        Hm = np.column_stack([hits(H, r) for r in R])
        bid = np.array([np.nan if pd.isna(r['bid']) or r['bid'] <= 0 else r['bid'] for r in R], float)
        ask = np.array([np.nan if pd.isna(r['ask']) or r['ask'] >= 1 else r['ask'] for r in R], float)
        fee = np.array([r['fee'] for r in R], float)
        b, s, worst = solve(Hm, bid, ask, fee)
        rec = dict(game=game, rungs=len(R), worst_case=round(float(worst), 4))
        if game in info:
            fs = js['fits'][game]
            w, _ = derivs.market_weights(H, O[O.game == game], -fs['home_spread'], fs['total'])
            if w is not None:
                b2, s2, wc2, ev2 = solve(Hm, bid, ask, fee, w=w, floor=-0.01)
                legs = [(R[i]['label'], 'buy', round(float(b2[i]), 3), ask[i]) for i in np.where(b2 > 1e-4)[0]] + \
                       [(R[i]['label'], 'sell', round(float(s2[i]), 3), bid[i]) for i in np.where(s2 > 1e-4)[0]]
                rec.update(ev_at_floor=round(ev2, 4), worst_at_floor=round(wc2, 4), legs=legs[:8])
        if worst > 0:
            rec['arb_legs'] = [(R[i]['label'], 'buy', round(float(b[i]), 3)) for i in np.where(b > 1e-4)[0]] + [(R[i]['label'], 'sell', round(float(s[i]), 3)) for i in np.where(s > 1e-4)[0]]
        out.append(rec)
    return out


if __name__ == '__main__':
    res = run()
    for r in res:
        print(f"{r['game']:9s} rungs {r['rungs']:4d} | best worst-case per $1 of units: {r['worst_case']*100:+.2f}c | EV with worst-case >= -1c: {r.get('ev_at_floor', float('nan'))*100:+.2f}c")
        if r.get('arb_legs'): print('   ARB:', r['arb_legs'])
        if r.get('ev_at_floor', 0) > 0.03: print('   legs:', r['legs'])
    json.dump(dict(stamp=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), games=res), open(os.path.join(HERE, 'out', 'coherence.json'), 'w'), default=float)
