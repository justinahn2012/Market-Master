#!/usr/bin/env python3
"""Paper (pretend-money) order-posting bot for Polymarket US NFL rungs. One cycle per run; state in out/paper.json.

Each cycle:
  1. rebuild fair values (scan_nfl)
  2. cancel paper orders whose fair value moved too close, or whose game starts within 15 minutes
  3. check open paper orders for fills.  Fill rule (deliberately strict): the market must have TRADED since the
     order was posted, at a price at or through ours.  Had our order really been resting, that trade would have hit it.
  4. post new paper orders where the real book leaves room >= margin from fair
  5. mark every filled order against the latest fair value (and, once the game starts, the last pre-game fair value)
No real orders are ever sent.
"""
import json, os, time, datetime as dt
import numpy as np, pandas as pd, requests

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'out', 'paper.json')
SIZE = 100            # shares per paper order
MAX_OPEN = 60         # cap on resting paper orders (each one costs a quote lookup per cycle), split evenly by group
GROUPS = ('full game', 'derivative', 'prop')
MARGIN = {'quotes': 0.015, 'model': 0.025, 'kalshi': 0.03}   # required distance from fair, by how the fair value was built
REBATE = 0.0125

from pmus import bbo


def is_filled(od, q):
    """Strict paper fill: the market traded since we posted, at a price at or through ours."""
    if not q or q.get('last') is None or q['traded'] <= od['traded_at_post'] + 1e-9: return False
    if od['action'] == 'bid': return q['last'] <= od['price'] + 1e-9
    return q['last'] >= od['price'] - 1e-9


def book():
    """One table of quotable rungs from this run's scan outputs (scan_nfl -> out/nfl_scan.json, derivs -> out/derivs.json)."""
    js = json.load(open(os.path.join(HERE, 'out', 'nfl_scan.json')))
    o = pd.DataFrame(js['rows']); meta = js['meta']
    o['label'] = o.kind + ' ' + o.side + ' ' + o.k.astype(int).astype(str)
    o['margin'] = o.fair_src.map(MARGIN); o['group'] = 'full game'
    rows = [o[['slug', 'game', 'label', 'kind', 'fair', 'fair_src', 'margin', 'bid', 'ask', 'tick', 'group']]]
    p = os.path.join(HERE, 'out', 'derivs.json')
    if os.path.exists(p):
        d = pd.DataFrame(json.load(open(p))['rows'])
        if len(d) and 'validated' in d:
            d = d[d.validated].copy()
            d['kind'] = d.family; d['fair_src'] = 'deriv model'; d['margin'] = np.maximum(0.03, 2 * d.unc); d['group'] = 'derivative'
            rows.append(d[['slug', 'game', 'label', 'kind', 'fair', 'fair_src', 'margin', 'bid', 'ask', 'tick', 'group']])
    p = os.path.join(HERE, 'out', 'props.json')
    if os.path.exists(p):
        d = pd.DataFrame(json.load(open(p))['rows'])
        if len(d): rows.append(d[['slug', 'game', 'label', 'kind', 'fair', 'fair_src', 'margin', 'bid', 'ask', 'tick', 'group']])
    B = pd.concat(rows).drop_duplicates('slug').set_index('slug')
    return B, meta


def cycle():
    s = requests.Session(); now = time.time()
    st = json.load(open(STATE)) if os.path.exists(STATE) else dict(orders=[], log=[])
    o, meta = book()
    start = lambda g: dt.datetime.fromisoformat(meta[g]['start'].replace('Z', '+00:00')).timestamp() if g in meta and meta[g].get('start') else 9e18
    # --- existing orders
    for od in st['orders']:
        row = o.loc[od['slug']] if od['slug'] in o.index else None
        fair = float(row.fair) if row is not None else None
        if fair is not None and now < start(od['game']):
            od.setdefault('fair_hist', []).append([int(now), round(fair, 4)]); od['fair_hist'] = od['fair_hist'][-200:]
        if od['status'] == 'filled':
            if fair is not None and now < start(od['game']): od['fair_last'] = fair      # frozen at kickoff = closing value
            continue
        if od['status'] != 'open': continue
        q = bbo(s, od['slug'])
        if is_filled(od, q):
            od.update(status='filled', t_fill=now, fill_size=min(SIZE, q['traded'] - od['traded_at_post']), fair_at_fill=fair if fair is not None else od['fair_at_post'], fair_last=fair if fair is not None else od['fair_at_post'])
            continue
        if q: od['traded_seen'] = q['traded']
        m = od.get('margin') or MARGIN.get(od['fair_src'], 0.025)
        dist = None if fair is None else ((fair - od['price']) if od['action'] == 'bid' else (od['price'] - fair))
        if start(od['game']) - now < 900: od.update(status='cancelled', why='kickoff', t_end=now)
        elif dist is None or dist < 0.6 * m: od.update(status='cancelled', why='fair moved', t_end=now)
    # --- settlement: filled orders keep status 'filled' and gain settle (final price of the quoted side) and pnl
    # once Polymarket US marks the market resolved
    todo = [od for od in st['orders'] if od['status'] == 'filled' and 'settle' not in od and (od['game'] not in meta or now > start(od['game']) + 3 * 3600)]
    for i in range(0, len(todo), 50):
        part = todo[i:i + 50]
        try:
            ms = s.get('https://gateway.polymarket.us/v1/markets?limit=100&' + '&'.join(f'slug={x["slug"]}' for x in part), timeout=40).json().get('markets', [])
        except Exception:
            continue
        res = {m['slug']: m for m in ms if m.get('status') == 'MARKET_STATUS_RESOLVED'}
        for od in part:
            m = res.get(od['slug'])
            if not m: continue
            v = float(json.loads(m['outcomePrices'])[0])
            sg = 1 if od['action'] == 'bid' else -1
            od.update(settle=v, pnl=round(sg * (v - od['price']) * od['fill_size'] + REBATE * od['price'] * (1 - od['price']) * od['fill_size'], 4), t_settle=now)
    # --- new orders: equal slots per group. Inventory cap (P3.5): one position per rung and side, so once a rung
    # has filled on a side we do not post that side again (stops stacking the same bet).
    open_ = [x for x in st['orders'] if x['status'] == 'open']
    open_keys = {(x['slug'], x['action']) for x in st['orders'] if x['status'] in ('open', 'filled')}
    for group in GROUPS:
        room = MAX_OPEN // len(GROUPS) - sum(1 for x in open_ if x.get('group', 'full game') == group)
        cand = o[(o.group == group) & (o.kind != 'win') & o.fair.between(0.15, 0.85)].copy()
        cand['hrs'] = [(start(g) - now) / 3600 for g in cand.game]
        cand['near'] = (cand.fair - 0.5).abs()            # rungs near 50c are the ones that actually trade
        cand['day'] = (cand.hrs // 24)
        cand = cand[(cand.hrs > 0.5) & ((cand.ask - cand.bid).fillna(1) >= 0.035)].sort_values(['day', 'near'])
        for slug, r in cand.iterrows():
            if room <= 0: break
            m = float(r.margin)
            for action, px in (('bid', np.floor((r.fair - m) / r.tick + 1e-9) * r.tick), ('ask', np.ceil((r.fair + m) / r.tick - 1e-9) * r.tick)):
                if room <= 0 or (slug, action) in open_keys: continue
                inside = (action == 'bid' and (pd.isna(r.bid) or px > r.bid + 1e-9) and (pd.isna(r.ask) or px < r.ask - 1e-9)) or \
                         (action == 'ask' and (pd.isna(r.ask) or px < r.ask - 1e-9) and (pd.isna(r.bid) or px > r.bid + 1e-9))
                if not inside or not (0.02 < px < 0.98): continue
                q = bbo(s, slug)
                if not q: continue
                st['orders'].append(dict(id=len(st['orders']) + 1, slug=slug, game=r.game, kind=r.kind, label=r.label, group=group, action=action, price=round(float(px), 4),
                                         fair_at_post=round(float(r.fair), 4), fair_src=r.fair_src, margin=round(m, 4), book_bid=None if pd.isna(r.bid) else float(r.bid),
                                         book_ask=None if pd.isna(r.ask) else float(r.ask), t_post=now, traded_at_post=q['traded'], status='open',
                                         fair_hist=[[int(now), round(float(r.fair), 4)]]))
                open_keys.add((slug, action)); room -= 1
    # --- summary
    O = pd.DataFrame(st['orders'])
    summ = dict(stamp=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), posted=len(O))
    if len(O):
        F = O[O.status == 'filled'].copy()
        summ.update(open=int((O.status == 'open').sum()), cancelled=int((O.status == 'cancelled').sum()), filled=len(F))
        O['group'] = O['group'].fillna('full game') if 'group' in O else 'full game'
        summ['by_group'] = {g: dict(open=int(((O.status == 'open') & (O.group == g)).sum()), filled=int(((O.status == 'filled') & (O.group == g)).sum())) for g in GROUPS}
        if len(F):
            sg = np.where(F.action == 'bid', 1, -1)
            F['edge_fill'] = sg * (F.fair_at_fill - F.price); F['edge_now'] = sg * (F.fair_last - F.price)
            reb = REBATE * F.price * (1 - F.price)
            summ.update(avg_edge_at_fill=round(float(F.edge_fill.mean()), 4), avg_edge_latest=round(float(F.edge_now.mean()), 4),
                        paper_pnl=round(float(((F.edge_now + reb) * F.fill_size).sum()), 2), shares=float(F.fill_size.sum()))
            if 'pnl' in F and F.pnl.notna().any():
                S = F[F.pnl.notna()]
                summ['settled'] = dict(orders=len(S), shares=float(S.fill_size.sum()), pnl=round(float(S.pnl.sum()), 2),
                                       marked_at_close=round(float(((S.edge_now + REBATE * S.price * (1 - S.price)) * S.fill_size).sum()), 2),
                                       by_group={g: dict(orders=int((S.group.fillna('full game') == g).sum()), pnl=round(float(S[S.group.fillna('full game') == g].pnl.sum()), 2)) for g in GROUPS})
    st['log'] = (st['log'] + [summ])[-2000:]; st['summary'] = summ
    json.dump(st, open(STATE, 'w'))
    return summ

if __name__ == '__main__':
    print(cycle())
