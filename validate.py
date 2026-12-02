#!/usr/bin/env python3
"""P2.2 walk-forward validation of the half / quarter / team-total model.

For each test season 2021-2025: train on all earlier seasons (2015 on). For each test game, weight training games to match
its closing spread and total exactly (scan_nfl.tilted) and read off probabilities for thresholds around the predicted median.
Baselines: (a) league-average frequency of the same event in training games; (b) normal approximation with mean and
spread from a linear fit on the closing lines.  Writes docs/MODEL.md.
"""
import os, numpy as np, pandas as pd
from scipy.stats import norm
import scan_nfl

HERE = os.path.dirname(os.path.abspath(__file__))
g = pd.read_csv(os.path.join(HERE, 'data', 'games.csv')); q = pd.read_csv(os.path.join(HERE, 'data', 'quarters.csv'))
g = g[g.result.notna() & g.spread_line.notna() & g.total_line.notna() & (g.season >= 2015)].merge(q, on='game_id').dropna(subset=['h1', 'h2', 'h3', 'h4', 'a1', 'a2', 'a3', 'a4'])
g = g[g.game_type == 'REG'].reset_index(drop=True)
A = {}
for side, us, th in (('a', 'a', 'h'), ('h', 'h', 'a')):
    pass
qa = lambda i: g[f'a{i}'] - (g[f'a{i-1}'] if i > 1 else 0); qh = lambda i: g[f'h{i}'] - (g[f'h{i-1}'] if i > 1 else 0)
# outcome variables, from the away team's point of view; s = away expected margin = -spread_line
V = {
    '1h spread': (g.a2 - g.h2), '1h total': (g.a2 + g.h2), '1q total': qa(1) + qh(1), '1q spread': qa(1) - qh(1),
    '2q total': qa(2) + qh(2), '3q total': qa(3) + qh(3),
    'fg away points': g.away_score, 'fg home points': g.home_score, '1h away points': g.a2, '1h home points': g.h2,
    '2h total (incl. OT)': (g.away_score + g.home_score) - (g.a2 + g.h2), '4q total (regulation)': qa(4) + qh(4),
}
V = {k: v.values.astype(float) for k, v in V.items()}
S = -g.spread_line.values; T = g.total_line.values; season = g.season.values
OFFS = (-6, -3, -1, 0, 1, 3, 6)

rows = []
for test in range(2021, 2026):
    tr = season < test; te = np.where(season == test)[0]
    Str, Ttr = S[tr], T[tr]
    X = np.c_[np.ones(tr.sum()), Str, Ttr]
    lin = {k: np.linalg.lstsq(X, v[tr], rcond=None)[0] for k, v in V.items()}
    sd = {k: np.std(v[tr] - X @ lin[k]) for k, v in V.items()}
    for i in te:
        base = np.exp(-0.5 * ((Str - S[i]) / 1.5) ** 2 - 0.5 * ((Ttr - T[i]) / 4.0) ** 2)
        w = scan_nfl.tilted(base, [Str, Ttr], [S[i], T[i]])
        for k, v in V.items():
            vt = v[tr]; med = np.floor(np.sum(w * vt)) + 0.5
            mu = np.array([1, S[i], T[i]]) @ lin[k]
            for o in OFFS:
                x = med + o
                p = float((w * (vt > x)).sum()); pl = float((vt > x).mean()); pn = float(1 - norm.cdf((x - mu) / sd[k]))
                rows.append((test, k, x - med, p, pl, pn, float(v[i] > x)))
R = pd.DataFrame(rows, columns=['season', 'family', 'off', 'model', 'league', 'normal', 'y'])
R.to_pickle('/tmp/validate.pkl')

# ---- normal approximation (the engine adopted after this validation): mean linear in (away expected margin, total);
#      spread families constant sd; point families sd = c*sqrt(mean)
def fit_normal(mask):
    X = np.c_[np.ones(mask.sum()), S[mask], T[mask]]; M = {}
    for k, v in V.items():
        b = np.linalg.lstsq(X, v[mask], rcond=None)[0]; r = v[mask] - X @ b; fit = X @ b
        if 'spread' in k: M[k] = dict(b=b.tolist(), sd=float(np.std(r)))
        else: M[k] = dict(b=b.tolist(), c=float(np.sqrt(np.mean(r ** 2 / np.maximum(fit, 1)))))
    return M
def p_normal(M, k, s, t, x):
    m = M[k]; mu = m['b'][0] + m['b'][1] * s + m['b'][2] * t
    sd = m['sd'] if 'sd' in m else m['c'] * np.sqrt(max(mu, 1))
    return float(1 - norm.cdf((x - mu) / sd))
nrows = []
for test in range(2021, 2026):
    M = fit_normal(season < test)
    for i in np.where(season == test)[0]:
        for k, v in V.items():
            m = M[k]; mu = m['b'][0] + m['b'][1] * S[i] + m['b'][2] * T[i]; med = np.floor(mu) + 0.5
            for o in OFFS: nrows.append((k, p_normal(M, k, S[i], T[i], med + o), float(v[i] > med + o)))
N = pd.DataFrame(nrows, columns=['family', 'normal_het', 'y'])
R['normal_het'] = N.normal_het.values      # same row order (season, game, family, offset)
import json
json.dump(dict(fitted_on='regular season 2015-2025', families=fit_normal(season <= 2025)), open(os.path.join(HERE, 'data', 'deriv_model.json'), 'w'), indent=1)

def calib(d, col):
    d = d.assign(bin=pd.qcut(d[col], 10, duplicates='drop'))
    c = d.groupby('bin', observed=True).agg(p=(col, 'mean'), y=('y', 'mean'), n=('y', 'size'))
    se = np.sqrt(c.y * (1 - c.y) / c.n)
    return float((c.p - c.y).abs().max()), float(((c.p - c.y).abs() / se).max())

out = []
for k, d in R.groupby('family'):
    b = {c: float(((d[c] - d.y) ** 2).mean()) for c in ('model', 'league', 'normal', 'normal_het')}
    worst, z = calib(d, 'model'); nworst, nz = calib(d, 'normal_het')
    yrs = d.groupby('season').apply(lambda x: ((x.model - x.y) ** 2).mean() - ((x.normal - x.y) ** 2).mean(), include_groups=False)
    out.append(dict(family=k, n=len(d), brier_model=b['model'], brier_league=b['league'], brier_normal=b['normal'],
                    skill_vs_league=1 - b['model'] / b['league'], beats_normal_years=int((yrs < 0).sum()), worst_decile_gap=worst, worst_decile_z=z,
                    bias=float((d.model - d.y).mean()), brier_engine=b['normal_het'], engine_worst_gap=nworst, engine_worst_z=nz,
                    engine_beats_league=b['normal_het'] < b['league']))
O = pd.DataFrame(out).sort_values('family')
O['pass'] = (O.worst_decile_gap < 0.015) & (O.brier_model < O.brier_league) & (O.brier_model <= O.brier_normal)
O['pass_loose'] = (O.worst_decile_z < 3) & (O.brier_model < O.brier_league)          # decile gaps within sampling noise
O['engine_pass'] = (O.engine_worst_z < 3) & O.engine_beats_league
pd.set_option('display.width', 200)
print(O.round(4).to_string(index=False))
with open(os.path.join(HERE, 'docs', 'MODEL.md'), 'w') as f:
    f.write('# Model validation (P2.2)\n\nWalk-forward, regular season 2021-2025. Each season is predicted using only earlier seasons (2015 on). '
            'Inputs: closing spread and total only (the live system also tunes to the full-game ladder, so it should do at least this well). '
            f'Thresholds at the predicted median and +/-1, 3, 6 points. {len(R):,} predictions.\n\n'
            'Brier: lower is better. Skill: 1 - Brier/league-average Brier. Worst decile gap: largest |predicted - observed| over ten probability bins; '
            'z: that gap in standard errors (above 3 suggests real miscalibration rather than noise). Beats-normal years: seasons (of 5) where the model beat the normal approximation.\n\n')
    f.write(O.round(4).to_markdown(index=False))
    f.write('\n\n`pass` = the pre-registered rule (worst decile gap < 1.5c and Brier no worse than either baseline). `pass_loose` = decile gaps within 3 standard errors and better than league average.\n')
