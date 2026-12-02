#!/usr/bin/env python3
"""NFL opportunity scanner.

For every full-game moneyline / spread / total rung this week it builds a fair value and compares it with the
Polymarket US order book (the exchange a US account trades on):

  fair value = the tight quotes on the other two exchanges (Kalshi, Polymarket international) when they exist,
               otherwise a key-number margin/total model fitted to those tight quotes for that game.

Outputs  out/nfl_scan.json  and prints the best spots:
  TAKE  : Polymarket US ask is below fair by more than the taker fee (or bid above fair)
  POST  : Polymarket US book is wide enough to rest an order at least `--margin` away from fair on one or both sides
Read-only public data. Polymarket US public quotes are up to 30 seconds old.
"""
import argparse, json, os, re, time
import numpy as np, pandas as pd, requests
from scipy.optimize import minimize_scalar

KALSHI = 'https://api.elections.kalshi.com/trade-api/v2'
PUS = 'https://gateway.polymarket.us/v1'
GAMMA = 'https://gamma-api.polymarket.com'
HERE = os.path.dirname(os.path.abspath(__file__))
KMAP = {'JAC': 'jax', 'LAR': 'la', 'WSH': 'was', 'WAS': 'was', 'LA': 'la'}
kc = lambda c: KMAP.get(c, c.lower())


# ------------------------------------------------------------------ key-number model
def tilted(base_w, cols, targets, iters=25):
    """Re-weight so the weighted average of each conditioning variable equals its target exactly.
    Plain similarity weights drift toward ordinary games when the target is extreme (a 14-point favourite, a 35 total)."""
    X = np.column_stack([c - t for c, t in zip(cols, targets)])
    sd = X.std(axis=0) + 1e-9; Z = X / sd; lam = np.zeros(Z.shape[1])
    for _ in range(iters):
        w = base_w * np.exp(np.clip(Z @ lam, -30, 30)); w /= w.sum()
        m = w @ Z
        if np.abs(m).max() < 1e-6: break
        C = (Z * w[:, None]).T @ Z - np.outer(m, m)
        try: lam -= np.linalg.solve(C + 1e-8 * np.eye(len(lam)), m)
        except np.linalg.LinAlgError: break
    w = base_w * np.exp(np.clip(Z @ lam, -30, 30))
    return w / w.sum()


class Model:
    """P(home margin >= k) and P(total >= k) from games since 2015 with a similar closing spread and total."""
    def __init__(self, path=os.path.join(HERE, 'data', 'games.csv'), min_season=2015):
        g = pd.read_csv(path)
        g = g[g.result.notna() & g.spread_line.notna() & g.total_line.notna() & (g.season >= min_season)]
        self.s = np.r_[g.spread_line.values, -g.spread_line.values]      # mirror so home/away are symmetric
        self.r = np.r_[g.result.values, -g.result.values]
        self.t = np.r_[g.total_line.values, g.total_line.values]
        self.tot = np.r_[g.total.values, g.total.values]
        self._c = {}
    def _wm(self, s, t):
        key = ('m', round(s, 3), round(t, 2))
        if key not in self._c:
            w = np.exp(-0.5 * ((self.s - s) / 1.5) ** 2 - 0.5 * ((self.t - t) / 4.0) ** 2)
            self._c[key] = tilted(w, [self.s, self.t], [s, t])
        return self._c[key]
    def _wt(self, t):
        key = ('t', round(t, 2))
        if key not in self._c:
            w = np.exp(-0.5 * ((self.t - t) / 2.0) ** 2)
            self._c[key] = tilted(w, [self.t], [t])
        return self._c[key]
    def margin_ge(self, k, s, t):
        return float((self._wm(s, t) * (self.r >= k)).sum())
    def total_ge(self, k, t):
        return float((self._wt(t) * (self.tot >= k)).sum())
    def prob(self, row, s, t):
        if row.kind == 'total': return self.total_ge(row.k, t)
        return self.margin_ge(row.k, s, t) if row.side == 'home' else 1 - self.margin_ge(-row.k + 1, s, t)


# ------------------------------------------------------------------ data pulls -> rows (game, kind, side, k, bid, ask)
def pull_intl(s):
    P = []
    ev = []
    for off in (0, 50, 100):
        d = s.get(f'{GAMMA}/events?series_id=12185&closed=false&limit=50&offset={off}', timeout=30).json()
        if not d: break
        ev += d
    for e in ev:
        if not re.fullmatch(r'nfl-[a-z]+-[a-z]+-\d{4}-\d\d-\d\d', e['slug']): continue
        _, a, h, *_ = e['slug'].split('-')
        ml = [m for m in e['markets'] if m.get('sportsMarketType') == 'moneyline']
        if not ml: continue
        an, hn = json.loads(ml[0]['outcomes'])
        for m in e['markets']:
            t, b, k = m.get('sportsMarketType'), m.get('bestBid'), m.get('bestAsk')
            if t not in ('moneyline', 'spreads', 'totals') or b is None or k is None: continue
            b, k = float(b), float(k)
            if t == 'moneyline':
                P += [dict(game=f'{a}@{h}', kind='win', side='away', k=1, bid=b, ask=k), dict(game=f'{a}@{h}', kind='win', side='home', k=1, bid=1 - k, ask=1 - b)]
            elif t == 'spreads':
                P.append(dict(game=f'{a}@{h}', kind='spread', side='away' if json.loads(m['outcomes'])[0] == an else 'home', k=int(np.ceil(abs(float(m['line'])))), bid=b, ask=k))
            else:
                P.append(dict(game=f'{a}@{h}', kind='total', side='over', k=int(np.ceil(float(m['line']))), bid=b, ask=k))
    return pd.DataFrame(P)

def pull_us(s):
    P = []; off = 0; meta = {}
    pat = re.compile(r'(aec|asc|tsc)-nfl-([a-z]+)-([a-z]+)-(\d{4}-\d\d-\d\d)(-(neg|pos|total)-[0-9pt]+)?$')
    while off < 80000:
        ms = s.get(f'{PUS}/markets?limit=500&offset={off}&closed=false&active=true', timeout=40).json().get('markets', [])
        if not ms: break
        off += len(ms)
        for m in ms:
            g = pat.match(m['slug'])
            if not g: continue
            a, h = g.group(2), g.group(3); game = f'{a}@{h}'
            meta[game] = dict(start=m.get('gameStartTime'), date=g.group(4))
            try: b = float(m['bestBidQuote']['value'])
            except Exception: b = np.nan
            try: k = float(m['bestAskQuote']['value'])
            except Exception: k = np.nan
            base = dict(game=game, slug=m['slug'], fee=m.get('feeCoefficient') or 0.11, tick=m.get('orderPriceMinTickSize') or 0.01)
            if g.group(1) == 'aec':
                P += [dict(base, kind='win', side='away', k=1, bid=b, ask=k, flip=False), dict(base, kind='win', side='home', k=1, bid=1 - k, ask=1 - b, flip=True)]
            elif g.group(1) == 'asc':
                L = float(m['line']); kk = int(np.ceil(abs(L)))
                if L < 0: P.append(dict(base, kind='spread', side='away', k=kk, bid=b, ask=k, flip=False))
                else: P.append(dict(base, kind='spread', side='home', k=kk, bid=1 - k, ask=1 - b, flip=True))   # "home -k" = short side of "away +k"
            else:
                P.append(dict(base, kind='total', side='over', k=int(np.ceil(float(m['line']))), bid=b, ask=k, flip=False))
    return pd.DataFrame(P), meta

def pull_kalshi(s, games):
    K = []
    def pair(x):
        for i in range(2, len(x) - 1):
            if f'{kc(x[:i])}@{kc(x[i:])}' in games: return kc(x[:i]), kc(x[i:])
    for ser, kind in [('KXNFLGAME', 'win'), ('KXNFLSPREAD', 'spread'), ('KXNFLTOTAL', 'total')]:
        ms = []
        for _ in range(8):
            r = s.get(f'{KALSHI}/markets?series_ticker={ser}&status=open&limit=1000', timeout=30)
            if r.status_code == 200: ms = r.json().get('markets', []); break
            time.sleep(3)
        for m in ms:
            p = m['ticker'].split('-'); g = pair(p[1][7:])
            if not g or m.get('yes_bid_dollars') in (None, ''): continue
            b, a = float(m['yes_bid_dollars']), float(m['yes_ask_dollars'])
            if kind == 'win': team, k = kc(p[2]), 1
            elif kind == 'spread': team, k = kc(re.sub(r'\d+$', '', p[2])), int(np.ceil(float(m['floor_strike'])))
            else: team, k = 'over', int(np.ceil(float(m['floor_strike'])))
            side = 'over' if kind == 'total' else ('away' if team == g[0] else 'home')
            K.append(dict(game=f'{g[0]}@{g[1]}', kind=kind, side=side, k=k, bid=b, ask=a))
        time.sleep(1.5)
    return pd.DataFrame(K)


# ------------------------------------------------------------------ fair values
def _axis(r):
    """put every rung on one axis per game: spreads/moneyline -> P(home margin >= x), totals -> P(total >= x)"""
    if r.kind == 'total': return 'T', r.k, False
    if r.side == 'home': return 'M', r.k, False
    return 'M', -r.k + 1, True                      # away covers k  <=>  NOT(home margin >= -k+1)

LOGIT = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
EXPIT = lambda x: 1 / (1 + np.exp(-x))

def calibrated(model, fit, pts, ax, x, drop=None):
    """model probability at x, corrected by the model's own miss at the nearest tight quotes (interpolated in logit space)"""
    base = model.margin_ge(x, fit['home_spread'], fit['total']) if ax == 'M' else model.total_ge(x, fit['total'])
    P = [(k, v) for k, v in pts if k != drop]
    if not P: return base
    ks = np.array([k for k, _ in P], float)
    res = np.array([LOGIT(v) - LOGIT(model.margin_ge(k, fit['home_spread'], fit['total']) if ax == 'M' else model.total_ge(k, fit['total'])) for k, v in P])
    o = np.argsort(ks); ks, res = ks[o], res[o]
    r = np.interp(x, ks, res)
    d = np.min(np.abs(ks - x))                       # fade the correction when the nearest quote is far away
    return float(EXPIT(LOGIT(base) + r * np.exp(-max(d - 1, 0) / 6.0)))

def fair_values(U, I, K, model, tight=0.021):
    key = ['game', 'kind', 'side', 'k']
    ref = []
    for nm, D in [('kalshi', K), ('intl', I)]:
        if D is None or D.empty: continue
        D = D[(D.bid > 0) & (D.ask < 1) & ((D.ask - D.bid) <= tight)].copy()
        D['mid'] = (D.bid + D.ask) / 2; D['src'] = nm
        ref.append(D[key + ['mid', 'src']])
    ref = pd.concat(ref) if ref else pd.DataFrame(columns=key + ['mid', 'src'])
    R = ref.groupby(key).agg(ref=('mid', 'mean'), nref=('mid', 'size')).reset_index()
    out = U.merge(R, on=key, how='left')
    fits, pts, loo = {}, {}, []
    for game, G in R.groupby('game'):
        sp, to = G[G.kind != 'total'], G[G.kind == 'total']
        if len(to) < 2 or len(sp) < 2: continue
        t_hat = minimize_scalar(lambda t: sum((model.total_ge(r.k, t) - r.ref) ** 2 for r in to.itertuples()), bounds=(28, 66), method='bounded').x
        s_hat = minimize_scalar(lambda x: sum((model.prob(r, x, t_hat) - r.ref) ** 2 for r in sp.itertuples()), bounds=(-25, 25), method='bounded').x
        fits[game] = dict(home_spread=round(float(s_hat), 2), total=round(float(t_hat), 1), n=len(G))
        acc = {}
        for r in G.itertuples():
            ax, x, flip = _axis(r); acc.setdefault((ax, x), []).append(1 - r.ref if flip else r.ref)
        for ax in ('M', 'T'):
            pts[(game, ax)] = sorted((x, float(np.mean(v))) for (a2, x), v in acc.items() if a2 == ax)
        for ax in ('M', 'T'):                         # leave-one-out check of the interpolator
            for x, v in pts[(game, ax)]:
                loo.append(dict(game=game, ax=ax, x=x, ref=v, raw=(model.margin_ge(x, s_hat, t_hat) if ax == 'M' else model.total_ge(x, t_hat)),
                                cal=calibrated(model, fits[game], pts[(game, ax)], ax, x, drop=x)))
    vals = []
    for r in out.itertuples():
        if r.game not in fits: vals.append(np.nan); continue
        ax, x, flip = _axis(r); p = calibrated(model, fits[r.game], pts[(r.game, ax)], ax, x)
        vals.append(1 - p if flip else p)
    out['model'] = vals
    out['fair'] = out.ref.fillna(out.model)
    out['fair_src'] = np.where(out.ref.notna(), 'quotes', np.where(out.model.notna(), 'model', 'none'))
    return out, fits, pd.DataFrame(loo)


def classify(out, margin=0.015, rebate=0.0125):
    o = out.copy()
    fee_at = lambda p, f: f * p * (1 - p)
    o['width'] = o.ask - o.bid
    o['take_buy'] = o.fair - o.ask - fee_at(o.ask, o.fee)          # buy this side at the US ask
    o['take_sell'] = o.bid - o.fair - fee_at(o.bid, o.fee)         # sell this side at the US bid
    o['take_edge'] = o[['take_buy', 'take_sell']].max(axis=1)
    # resting orders: improve the book by one tick but stay >= margin away from fair
    o['post_bid'] = np.where(o.fair - margin > o.bid.fillna(0) + o.tick * 0.999, np.floor((o.fair - margin) / o.tick + 1e-9) * o.tick, np.nan)
    o['post_ask'] = np.where(o.fair + margin < o.ask.fillna(1) - o.tick * 0.999, np.ceil((o.fair + margin) / o.tick - 1e-9) * o.tick, np.nan)
    o['post_edge'] = np.fmax(o.fair - o.post_bid, o.post_ask - o.fair) + rebate * o.fair * (1 - o.fair)
    return o


def run_scan(margin=0.015, session=None):
    s = session or requests.Session()
    U, meta = pull_us(s); I = pull_intl(s); K = pull_kalshi(s, set(U.game))
    out, fits, loo = fair_values(U[~U.flip].copy(), I, K, Model())      # one row per Polymarket US market (its own "long" side)
    o = classify(out, margin)
    o = o[o.fair.notna() & o.fair.between(0.03, 0.97)].copy()
    o['start'] = o.game.map(lambda g: meta[g]['start'])
    return o, fits, loo, meta, dict(us=len(U[~U.flip]), intl=len(I), kalshi=len(K))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--margin', type=float, default=0.015); ap.add_argument('--out', default=os.path.join(HERE, 'out'))
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    o, fits, loo, meta, n = run_scan(a.margin)
    stamp = time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())
    print(f'{stamp}: {n["us"]} Polymarket US rungs, {n["intl"]} intl, {n["kalshi"]} Kalshi | fair value from quotes: {(o.fair_src == "quotes").sum()}, from model: {(o.fair_src == "model").sum()}')
    acc = {}
    if len(loo):
        e_raw, e_cal = (loo.raw - loo.ref).abs(), (loo.cal - loo.ref).abs()
        acc = dict(n=len(loo), raw_mae=round(float(e_raw.mean()), 4), cal_mae=round(float(e_cal.mean()), 4), cal_p90=round(float(e_cal.quantile(.9)), 4))
        print('fair-value accuracy, leave-one-out on %d tight quotes: raw model mean abs error %.4f -> calibrated %.4f (90th pct %.4f)' % (len(loo), e_raw.mean(), e_cal.mean(), e_cal.quantile(.9)))
    cols = ['game', 'kind', 'side', 'k', 'bid', 'ask', 'fair', 'fair_src']
    T = o[o.take_edge > 0].sort_values('take_edge', ascending=False)
    print(f'\nTAKE (edge after taker fee): {len(T)}'); print(T[cols + ['take_edge']].head(12).round(3).to_string(index=False))
    Pm = o[o.post_bid.notna() | o.post_ask.notna()].sort_values('width', ascending=False)
    print(f'\nPOST (room to rest an order >= {a.margin*100:.1f}c from fair): {len(Pm)} of {len(o)} rungs | by type', Pm.kind.value_counts().to_dict(), '| by fair source', Pm.fair_src.value_counts().to_dict())
    print(Pm[cols + ['post_bid', 'post_ask', 'post_edge']].head(10).round(3).to_string(index=False))
    js = dict(stamp=stamp, fits=fits, meta=meta, accuracy=acc, counts=n, rows=json.loads(o.round(4).to_json(orient='records')))
    json.dump(js, open(os.path.join(a.out, 'nfl_scan.json'), 'w'))
