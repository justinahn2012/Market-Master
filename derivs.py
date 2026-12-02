#!/usr/bin/env python3
"""Derivative-market scanner: first half, quarters and team totals on Polymarket US.

Nobody quotes these tightly on the other exchanges, so fair value comes from a distribution model:
for a game with a given point spread and total, what happened by period in past games with a similar spread and total
(2015 onward, weighted by similarity)?  Each ladder is then nudged to agree with any tight quote on that same ladder.

Writes out/derivs.json.  Read-only.
"""
import json, os, re, time
import numpy as np, pandas as pd, requests
import scan_nfl

HERE = os.path.dirname(os.path.abspath(__file__))
PUS = scan_nfl.PUS
LOGIT, EXPIT = scan_nfl.LOGIT, scan_nfl.EXPIT


class History:
    """per-period scores for every game since 2015, both orientations, so 'away' and 'home' are treated alike"""
    def __init__(self):
        g = pd.read_csv(os.path.join(HERE, 'data', 'games.csv'))
        q = pd.read_csv(os.path.join(HERE, 'data', 'quarters.csv'))
        g = g[g.result.notna() & g.spread_line.notna() & g.total_line.notna() & (g.season >= 2015)].merge(q, on='game_id')
        g = g.dropna(subset=['h1', 'h2', 'h3', 'h4', 'a1', 'a2', 'a3', 'a4'])
        A = dict(s=-g.spread_line.values, t=g.total_line.values)         # s = AWAY team's expected margin
        H = dict(s=g.spread_line.values, t=g.total_line.values)          # mirrored: treat the home team as "away"
        def per(us, them, usf, themf):
            d = {}
            cu = [np.zeros(len(g))] + [g[f'{us}{i}'].values for i in (1, 2, 3, 4)]; ct = [np.zeros(len(g))] + [g[f'{them}{i}'].values for i in (1, 2, 3, 4)]
            for i in (1, 2, 3, 4): d[f'{i}q'] = (cu[i] - cu[i - 1], ct[i] - ct[i - 1])
            d['1h'] = (cu[2], ct[2]); d['2h'] = (g[usf].values - cu[2], g[themf].values - ct[2]); d['fg'] = (g[usf].values, g[themf].values)
            return d
        pa, ph = per('a', 'h', 'away_score', 'home_score'), per('h', 'a', 'home_score', 'away_score')
        self.s = np.r_[A['s'], H['s']]; self.t = np.r_[A['t'], H['t']]
        self.us = {k: np.r_[pa[k][0], ph[k][0]] for k in pa}; self.them = {k: np.r_[pa[k][1], ph[k][1]] for k in pa}
        self.n = len(g); self.season = np.r_[g.season.values, g.season.values]

        self._c = {}

    def w(self, s, t, mask=None):
        key = (round(s, 3), round(t, 2), None if mask is None else id(mask))
        if key not in self._c:
            w = np.exp(-0.5 * ((self.s - s) / 1.5) ** 2 - 0.5 * ((self.t - t) / 4.0) ** 2)
            if mask is not None: w = w * mask
            self._c[key] = scan_nfl.tilted(w, [self.s, self.t], [s, t])
        return self._c[key]

    def prob(self, s, t, period, what, x, mask=None):
        """s = away team's expected full-game margin.  what: 'margin_gt' (away margin > x), 'total_gt', 'away_gt', 'home_gt', 'away_win', 'home_win', 'draw'"""
        w = self.w(s, t, mask); u, v = self.us[period], self.them[period]
        if what == 'margin_gt': hit = (u - v) > x
        elif what == 'total_gt': hit = (u + v) > x
        elif what == 'away_gt': hit = u > x
        elif what == 'home_gt': hit = v > x
        elif what == 'away_win': hit = u > v
        elif what == 'home_win': hit = v > u
        else: hit = u == v
        return float((w * hit).sum()), float(1 / (w ** 2).sum())


PAT = [  # (regex on slug after the date, period, what, ladder name, whether the 2nd half rule is involved)
    (r'^asc-nfl-(\w+)-(\w+)-[\d-]+-(1h|2h|1q|2q|3q|4q)-(neg|pos)-(\d+)pt5$', 'spread'),
    (r'^tsc-nfl-(\w+)-(\w+)-[\d-]+-(1h|2h|1q|2q|3q|4q)-(\d+)pt5$', 'total'),
    (r'^tsc-nfl-(\w+)-(\w+)-[\d-]+-tt(1h|2h)?-(\w+)-(\d+)pt5$', 'team'),
    (r'^atc-nfl-(\w+)-(\w+)-[\d-]+-winner-(1h|2h|1q|2q|3q|4q)-(\w+)$', 'winner'),
]

def parse(slug):
    for rx, kind in PAT:
        m = re.match(rx, slug)
        if not m: continue
        a, h = m.group(1), m.group(2)
        if kind == 'spread':
            x = int(m.group(5)) + 0.5
            return dict(game=f'{a}@{h}', period=m.group(3), what='margin_gt', x=(x if m.group(4) == 'neg' else -x), ladder=f'{m.group(3)} spread', label=f"{a.upper()} {'-' if m.group(4)=='neg' else '+'}{x} ({m.group(3).upper()})")
        if kind == 'total':
            x = int(m.group(4)) + 0.5
            return dict(game=f'{a}@{h}', period=m.group(3), what='total_gt', x=x, ladder=f'{m.group(3)} total', label=f'Over {x} ({m.group(3).upper()})')
        if kind == 'team':
            per = m.group(3) or 'fg'; team = m.group(4); x = int(m.group(5)) + 0.5
            if team not in (a, h): return None
            return dict(game=f'{a}@{h}', period=per, what='away_gt' if team == a else 'home_gt', x=x, ladder=f'{per} {team} points', label=f"{team.upper()} over {x}" + ('' if per == 'fg' else f' ({per.upper()})'))
        if kind == 'winner':
            who = m.group(4)
            what = 'draw' if who == 'draw' else 'away_win' if who == a else 'home_win' if who == h else None
            if not what: return None
            return dict(game=f'{a}@{h}', period=m.group(3), what=what, x=0, ladder=f'{m.group(3)} winner {who}', label=f"{who.upper()} wins {m.group(3).upper()}" if who != 'draw' else f'{m.group(3).upper()} tied')
    return None


def market_weights(H, G, s0, t0):
    """Weights over past games such that the weighted FULL-GAME results reproduce this game's market:
    start from games with broadly similar lines, then tilt until P(margin >= k) and P(total >= k) match the fair values
    of the full-game ladder.  Any period probability read off these weights is then consistent with the full-game prices."""
    base = np.exp(-0.5 * ((H.s - s0) / 4.0) ** 2 - 0.5 * ((H.t - t0) / 7.0) ** 2)
    am = H.us['fg'] - H.them['fg']; tot = H.us['fg'] + H.them['fg']
    cons = []
    for r in G.itertuples():
        if not (0.08 <= r.fair <= 0.92): continue
        if r.kind == 'total': cons.append(('T', r.k, (tot >= r.k).astype(float), r.fair, r.fair_src))
        elif r.side == 'away': cons.append(('M', r.k, (am >= r.k).astype(float), r.fair, r.fair_src))
        else: cons.append(('M', -r.k + 0.5, (am <= -r.k).astype(float), r.fair, r.fair_src))
    def pick(ax, n=6):
        c = sorted([x for x in cons if x[0] == ax], key=lambda x: x[1])
        if len(c) <= n: return c, []
        idx = set(np.round(np.linspace(0, len(c) - 1, n)).astype(int))
        return [x for i, x in enumerate(c) if i in idx], [x for i, x in enumerate(c) if i not in idx]
    (um, hm), (ut, ht) = pick('M'), pick('T')
    use, hold = um + ut, hm + ht
    if len(use) < 4: return None, None
    w = scan_nfl.tilted(base, [c[2] for c in use], [c[3] for c in use], iters=60)
    fit_err = max(abs(float((w * c[2]).sum()) - c[3]) for c in use)
    hold_err = float(np.mean([abs(float((w * c[2]).sum()) - c[3]) for c in hold])) if hold else None
    return w, dict(fit_err=round(fit_err, 4), holdout_mae=None if hold_err is None else round(hold_err, 4), neff=round(float(1 / (w ** 2).sum())), n_cons=len(use))


def run(margin=0.03, session=None, scan=None):
    s = session or requests.Session()
    if scan is None:
        js = json.load(open(os.path.join(HERE, 'out', 'nfl_scan.json'))); fits = js['fits']; O = pd.DataFrame(js['rows'])
    else:
        O, fits = scan
    rows = []; off = 0
    while off < 80000:
        ms = s.get(f'{PUS}/markets?limit=500&offset={off}&closed=false&active=true', timeout=40).json().get('markets', [])
        if not ms: break
        off += len(ms)
        for m in ms:
            if '-nfl-' not in m['slug']: continue
            p = parse(m['slug'])
            if not p or p['game'] not in fits: continue
            q = lambda k: float(m[k]['value']) if m.get(k) and m[k].get('value') not in (None, '') else np.nan
            rows.append(dict(p, slug=m['slug'], bid=q('bestBidQuote'), ask=q('bestAskQuote'), fee=m.get('feeCoefficient') or 0.11, tick=m.get('orderPriceMinTickSize') or 0.01, start=m.get('gameStartTime')))
    D = pd.DataFrame(rows)
    H = History(); W = {}; info = {}
    for game in D.game.unique():
        w, inf = market_weights(H, O[O.game == game], -fits[game]['home_spread'], fits[game]['total'])
        if w is not None: W[game] = w; info[game] = inf
    D = D[D.game.isin(W)].copy()
    def pr(r):
        w = W[r.game]; u, v = H.us[r.period], H.them[r.period]
        hit = {'margin_gt': (u - v) > r.x, 'total_gt': (u + v) > r.x, 'away_gt': u > r.x, 'home_gt': v > r.x, 'away_win': u > v, 'home_win': v > u, 'draw': u == v}[r.what]
        return float((w * hit).sum())
    D['raw'] = [pr(r) for r in D.itertuples()]
    D['neff'] = D.game.map(lambda g: info[g]['neff'])
    D['width'] = D.ask - D.bid; D['mid'] = (D.bid + D.ask) / 2
    tight = (D.width <= 0.021) & D.mid.between(0.04, 0.96)
    cal, loo = [], []
    for (game, ladder), G in D.groupby(['game', 'ladder']):
        T = G[tight.loc[G.index]]
        for r in G.itertuples():
            ref = T[T.index != r.Index]
            if len(ref):
                res = (LOGIT(ref.mid.values) - LOGIT(ref.raw.values)); d = np.abs(ref.x.values - r.x)
                wgt = np.exp(-d / 4.0); adj = float((wgt * res).sum() / wgt.sum()) * float(np.exp(-max(d.min() - 1, 0) / 8.0))
                c = float(EXPIT(LOGIT(r.raw) + adj))
            else: c = r.raw
            cal.append((r.Index, c))
            if tight.loc[r.Index]: loo.append(dict(slug=r.slug, game=game, ladder=ladder, mid=r.mid, raw=r.raw, cal=c, had_ref=len(ref) > 0))
    D['fair'] = pd.Series(dict(cal)); L = pd.DataFrame(loo)
    anc = D[tight].groupby(['game', 'ladder']).size()
    D['anchored'] = [(r.game, r.ladder) in anc.index for r in D.itertuples()]
    fee = lambda p, f: f * p * (1 - p)
    D['take_buy'] = D.fair - D.ask - fee(D.ask, D.fee); D['take_sell'] = D.bid - D.fair - fee(D.bid, D.fee)
    D['take_edge'] = D[['take_buy', 'take_sell']].max(axis=1)
    D['post_bid'] = np.where(D.fair - margin > D.bid.fillna(0) + D.tick * 0.999, np.floor((D.fair - margin) / D.tick + 1e-9) * D.tick, np.nan)
    D['post_ask'] = np.where(D.fair + margin < D.ask.fillna(1) - D.tick * 0.999, np.ceil((D.fair + margin) / D.tick - 1e-9) * D.tick, np.nan)
    return D, L, info


if __name__ == '__main__':
    D, L, info = run()
    D = D[D.fair.between(0.03, 0.97)]
    print(len(D), 'derivative rungs priced across', D.game.nunique(), 'games')
    print('how well the weights reproduce each game\'s full-game prices (fit error on rungs used / average error on rungs held out / effective number of past games):')
    for g, i in info.items(): print(f"  {g:9s} fit {i['fit_err']:.4f}  holdout {i['holdout_mae']}  games {i['neff']}")
    D['fam'] = D.ladder.str.replace(r' [a-z]+ points$', ' team points', regex=True).str.replace(r'winner \w+', 'winner', regex=True)
    if len(L):
        L['fam'] = L.ladder.str.replace(r' [a-z]+ points$', ' team points', regex=True).str.replace(r'winner \w+', 'winner', regex=True)
        print('model vs the %d tight Polymarket US derivative quotes: mean abs error %.4f, bias %+.4f' % (len(L), (L.raw - L.mid).abs().mean(), (L.raw - L.mid).mean()))
        print(L[['game', 'ladder', 'mid', 'raw']].round(3).to_string(index=False))
    print('\nby family:'); print(D.groupby('fam').agg(rungs=('slug', 'size'), width=('width', 'median'), take_2c=('take_edge', lambda x: (x > 0.02).sum()), take_5c=('take_edge', lambda x: (x > 0.05).sum()), post=('post_bid', lambda x: x.notna().sum())).round(3).to_string())
    ok = (D.neff >= 80) & ~D.period.eq('2h')
    T = D[(D.take_edge > 0.02) & ok].sort_values('take_edge', ascending=False)
    print(f'\nTAKE candidates (model edge > 2c after fee; 2nd-half markets and thin-history games excluded): {len(T)} | by game', T.game.value_counts().to_dict())
    print(T[['game', 'label', 'bid', 'ask', 'fair', 'anchored', 'neff', 'take_edge']].head(25).round(3).to_string(index=False))
    js = dict(stamp=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), info=info, rows=json.loads(D.drop(columns=['fam']).round(4).to_json(orient='records')))
    json.dump(js, open(os.path.join(HERE, 'out', 'derivs.json'), 'w'))
