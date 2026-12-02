#!/usr/bin/env python3
"""N2: minimum-variance hedge of each derivative rung with the game's deep full-game markets.

For a game, the scenario book (derivs.History, weighted by derivs.market_weights to reproduce the game's full-game prices)
gives each market's 0/1 payoff in every scenario. Regress the derivative's payoff on the hedge instruments' payoffs
(weighted least squares, the minimum-variance hedge) and report how much variance is left, and what the hedge costs
in taker fees per unit of the derivative.  Hedge set: moneyline, the spread rung nearest 50c, the total rung nearest 50c.
"""
import json, os, numpy as np, pandas as pd
import derivs

HERE = os.path.dirname(os.path.abspath(__file__))

def main():
    js = json.load(open(os.path.join(HERE, 'out', 'nfl_scan.json'))); O = pd.DataFrame(js['rows'])
    D = pd.DataFrame(json.load(open(os.path.join(HERE, 'out', 'derivs.json')))['rows'])
    D = D[D.validated & D.fair.between(0.15, 0.85)]
    H = derivs.History(); am = H.us['fg'] - H.them['fg']; tot = H.us['fg'] + H.them['fg']
    rows = []
    for game in D.game.unique():
        G = O[O.game == game]; f = js['fits'][game]
        w, _ = derivs.market_weights(H, G, -f['home_spread'], f['total'])
        if w is None: continue
        sp = G[G.kind == 'spread'].assign(d=lambda x: (x.fair - .5).abs()).nsmallest(1, 'd').iloc[0]
        tt = G[G.kind == 'total'].assign(d=lambda x: (x.fair - .5).abs()).nsmallest(1, 'd').iloc[0]
        X = np.column_stack([(am > 0), (am >= sp.k) if sp.side == 'away' else (-am >= sp.k), tot >= tt.k]).astype(float)
        fee_h = np.array([0.0025, 0.11 * sp.fair * (1 - sp.fair), 0.11 * tt.fair * (1 - tt.fair)])   # moneyline books are ~0.25c wide
        sw = np.sqrt(w)
        for r in D[D.game == game].itertuples():
            u, v = H.us[r.period], H.them[r.period]
            y = {'margin_gt': (u - v) > r.x, 'total_gt': (u + v) > r.x, 'away_gt': u > r.x, 'home_gt': v > r.x}[r.what].astype(float)
            Xc = np.column_stack([np.ones(len(y)), X])
            beta = np.linalg.lstsq(Xc * sw[:, None], y * sw, rcond=None)[0]
            res = y - Xc @ beta
            var0 = float(w @ (y - w @ y) ** 2); var1 = float(w @ (res - w @ res) ** 2)
            rows.append(dict(game=game, family=r.family, label=r.label, fair=r.fair, red=1 - var1 / var0,
                             hedge_cost=float(np.abs(beta[1:]) @ fee_h), margin=max(0.03, 2 * r.unc), b_ml=beta[1], b_sp=beta[2], b_tot=beta[3]))
    R = pd.DataFrame(rows)
    print(f'{len(R)} validated derivative rungs, {R.game.nunique()} games')
    print('variance cut by the hedge: median %.0f%%, 25th pct %.0f%%, 75th pct %.0f%%' % (R.red.median() * 100, R.red.quantile(.25) * 100, R.red.quantile(.75) * 100))
    print('hedge taker cost per unit: median %.2fc vs posting margin median %.2fc' % (R.hedge_cost.median() * 100, R.margin.median() * 100))
    print(R.groupby('family').agg(n=('red', 'size'), var_cut=('red', 'median'), hedge_cost=('hedge_cost', 'median'), margin=('margin', 'median')).round(3).to_string())
    R.to_csv('/tmp/hedge.csv', index=False)

if __name__ == '__main__':
    main()
