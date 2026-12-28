"""N26: favorite wins but doesn't cover. Package = favorite moneyline + underdog spread at closing book prices.
Walk-forward by season; see docs/HYPOTHESES.md N26."""
import numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

def imp(o):
    o = np.asarray(o, float)
    with np.errstate(divide='ignore', invalid='ignore'):
        return np.where(o < 0, -o / (-o + 100.0), 100.0 / (o + 100.0))
G = pd.read_csv('data/games.csv')
G = G[G.game_type.isin(['REG', 'WC', 'DIV', 'CON', 'SB']) & G.result.notna()].dropna(subset=['spread_line', 'home_moneyline', 'away_moneyline', 'home_spread_odds', 'away_spread_odds', 'total_line']).copy()
G = G[G.spread_line.abs() >= 1.5]
hf = G.spread_line > 0
G['s'] = G.spread_line.abs(); G['m'] = np.where(hf, G.result, -G.result)
G['c_ml'] = imp(np.where(hf, G.home_moneyline, G.away_moneyline)); G['c_mld'] = imp(np.where(hf, G.away_moneyline, G.home_moneyline))
G['c_sp'] = imp(np.where(hf, G.away_spread_odds, G.home_spread_odds)); G['c_spf'] = imp(np.where(hf, G.home_spread_odds, G.away_spread_odds))
ml_pay = np.where(G.m > 0, 1.0, np.where(G.m == 0, G.c_ml, 0.0))
sp_pay = np.where(G.m < G.s, 1.0, np.where(G.m == G.s, G.c_sp, 0.0))
G['cost'] = G.c_ml + G.c_sp; G['profit'] = ml_pay + sp_pay - G.cost
G['y'] = ((G.m > 0) & (G.m < G.s)).astype(int)
G['implied_mid'] = G.cost - 1
G['p_win'] = G.c_ml / (G.c_ml + G.c_mld); G['p_cover'] = G.c_spf / (G.c_spf + G.c_sp)
G['mkt_mid'] = G.p_win - G.p_cover
G['vig_ml'] = G.c_ml + G.c_mld - 1; G['vig_sp'] = G.c_sp + G.c_spf - 1
G['fav_tt'] = G.total_line / 2 + G.s / 2; G['dog_tt'] = G.total_line / 2 - G.s / 2
G['half'] = (G.s % 1 != 0).astype(int)
for k in (3, 7, 10, 14): G[f'key{k}'] = (G.s > k).astype(int)
G['keys_inside'] = sum(G[f'key{k}'] for k in (3, 7, 10, 14))
G['home_fav'] = hf.astype(int)
G['rest_diff'] = np.nan_to_num(np.where(hf, G.home_rest - G.away_rest, G.away_rest - G.home_rest))
G['div_game'] = G.div_game.fillna(0)
G['playoff'] = (G.game_type != 'REG').astype(int)
G['dome'] = G.roof.isin(['dome', 'closed']).astype(int); G['grass'] = G.surface.fillna('').str.contains('grass').astype(int)
G['temp'] = G.temp.fillna(G.temp.median()); G['wind'] = G.wind.fillna(0)
G = G.sort_values(['season', 'week']).reset_index(drop=True)
F = ['s', 'p_win', 'p_cover', 'mkt_mid', 'implied_mid', 'total_line', 'fav_tt', 'dog_tt', 'half', 'key3', 'key7', 'key10', 'key14', 'keys_inside',
     'vig_ml', 'vig_sp', 'home_fav', 'div_game', 'rest_diff', 'week', 'playoff', 'dome', 'grass', 'temp', 'wind', 'gap', 'hist_mid']

def hist_feats(train, test):
    """From training seasons only: historical P(win) and P(middle) for games with a similar spread."""
    out = []
    for s in test.s.values:
        T = train[(train.s - s).abs() <= 1.0]
        out.append(((T.m > 0).mean(), ((T.m > 0) & (T.m < T.s)).mean()))
    a = np.array(out); return a[:, 0], a[:, 1]

preds = []
for season in range(2012, 2027):
    tr, te = G[G.season < season].copy(), G[G.season == season].copy()
    if te.empty: continue
    for D in (tr, te):
        w, mid = hist_feats(tr, D)
        w = np.where(np.isnan(w), D.p_win, w); mid = np.where(np.isnan(mid), D.mkt_mid, mid)
        D['gap'] = D.p_win - w; D['hist_mid'] = mid
    for name, mdl in (('logit', make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000))),
                      ('boost', HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=40))):
        mdl.fit(tr[F], tr.y); te[f'p_{name}'] = mdl.predict_proba(te[F])[:, 1]
    preds.append(te)
P = pd.concat(preds)
rng = np.random.default_rng(26)
def boot(v):
    v = np.asarray(v); b = [v[rng.integers(0, len(v), len(v))].mean() for _ in range(4000)]
    return v.mean(), np.percentile(b, 2.5), np.percentile(b, 97.5)

print(f'games {len(G)} (2006-2026), out-of-sample {len(P)} (2012-2026); middle hit rate {G.y.mean():.3f}; avg package cost {G.cost.mean():.3f}')
print('\nCalibration before any model: market implied middle (cost - 1, with vig) vs actual, by spread')
for lo, hi in ((1.5, 3), (3.5, 6), (6.5, 9.5), (10, 30)):
    S = G[(G.s >= lo) & (G.s <= hi)]
    m, l, h = boot(S.profit)
    print(f'  spread {lo:>4}-{hi:<4} games {len(S):5d}  implied {S.implied_mid.mean():.3f}  vig-free {S.mkt_mid.mean():.3f}  actual {S.y.mean():.3f}  always-bet profit {m*100:+.1f}c [{l*100:+.1f},{h*100:+.1f}]')
print('\nModel quality (out of sample, Brier; lower is better)')
for c in ('mkt_mid', 'p_logit', 'p_boost'):
    print(f'  {c:8s} {((P[c] - P.y) ** 2).mean():.5f}')
print('\nBetting: bet when model probability - implied (cost - 1) > threshold; threshold picked each season from the previous 3 seasons')
for name in ('logit', 'boost'):
    P['edge'] = P[f'p_{name}'] - P.implied_mid; bets = []
    for season in range(2015, 2027):
        past = P[(P.season >= season - 3) & (P.season < season)]
        thr = max((0.0, 0.01, 0.02, 0.03, 0.05), key=lambda t: past[past.edge > t].profit.sum() if (past.edge > t).sum() >= 20 else -1e9)
        cur = P[(P.season == season) & (P.edge > thr)]; bets.append(cur.assign(thr=thr))
    B = pd.concat(bets)
    m, l, h = boot(B.profit)
    print(f'  {name}: bets {len(B)} of {len(P[P.season >= 2015])} games  hit {B.y.mean():.3f} vs implied {B.implied_mid.mean():.3f}  profit/bet {m*100:+.2f}c [{l*100:+.2f},{h*100:+.2f}]')
    for a, b in ((2015, 2018), (2019, 2022), (2023, 2026)):
        S = B[(B.season >= a) & (B.season <= b)]
        if len(S): print(f'      {a}-{b}: bets {len(S)}  profit/bet {S.profit.mean()*100:+.2f}c')
P.to_csv('/tmp/n26_preds.csv', index=False)
