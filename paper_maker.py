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
import scan_nfl

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'out', 'paper.json')
SIZE = 100            # shares per paper order
MAX_OPEN = 60         # cap on resting paper orders (each one costs a quote lookup per cycle)
MARGIN = {'quotes': 0.015, 'model': 0.025}   # required distance from fair, by how the fair value was built
REBATE = 0.0125

def bbo(s, slug):
    for _ in range(3):
        r = s.get(f'{scan_nfl.PUS}/markets/{slug}/bbo', timeout=8)
        if r.status_code == 200:
            d = r.json()['marketData']; f = lambda k: float(d[k]['value']) if d.get(k) and d[k].get('value') not in (None, '') else None
            return dict(traded=float(d.get('sharesTraded') or 0), last=f('lastTradePx'), bid=f('bestBid'), ask=f('bestAsk'))
        time.sleep(2.5)
    return None

def is_filled(od, q):
    """Strict paper fill: the market traded since we posted, at a price at or through ours."""
    if not q or q.get('last') is None or q['traded'] <= od['traded_at_post'] + 1e-9: return False
    if od['action'] == 'bid': return q['last'] <= od['price'] + 1e-9
    return q['last'] >= od['price'] - 1e-9


def cycle():
    s = requests.Session(); now = time.time()
    st = json.load(open(STATE)) if os.path.exists(STATE) else dict(orders=[], log=[])
    o, fits, loo, meta, n = scan_nfl.run_scan(0.015, s)
    o = o.set_index('slug'); o = o[~o.index.duplicated()]
    start = lambda g: dt.datetime.fromisoformat(meta[g]['start'].replace('Z', '+00:00')).timestamp() if g in meta and meta[g].get('start') else 9e18
    # --- existing orders
    for od in st['orders']:
        row = o.loc[od['slug']] if od['slug'] in o.index else None
        fair = float(row.fair) if row is not None else None
        if od['status'] == 'filled':
            if fair is not None and now < start(od['game']): od['fair_last'] = fair      # frozen at kickoff = closing value
            continue
        if od['status'] != 'open': continue
        q = bbo(s, od['slug']); time.sleep(0.6)
        if is_filled(od, q):
            od.update(status='filled', t_fill=now, fill_size=min(SIZE, q['traded'] - od['traded_at_post']), fair_at_fill=fair if fair is not None else od['fair_at_post'], fair_last=fair if fair is not None else od['fair_at_post'])
            continue
        if q: od['traded_seen'] = q['traded']
        m = MARGIN[od['fair_src']]
        dist = (fair - od['price']) if od['action'] == 'bid' else (od['price'] - fair) if fair is not None else None
        if start(od['game']) - now < 900: od.update(status='cancelled', why='kickoff', t_end=now)
        elif dist is None or dist < 0.6 * m: od.update(status='cancelled', why='fair moved', t_end=now)
    # --- new orders
    open_keys = {(x['slug'], x['action']) for x in st['orders'] if x['status'] == 'open'}
    room = MAX_OPEN - len(open_keys)
    cand = o[(o.kind != 'win') & o.fair.between(0.15, 0.85)].copy()
    cand['hrs'] = [(start(g) - now) / 3600 for g in cand.game]
    cand['near'] = (cand.fair - 0.5).abs()            # rungs near the main line are the ones that actually trade
    cand['day'] = (cand.hrs // 24)
    cand = cand[(cand.hrs > 0.5) & (cand.width >= 0.035)].sort_values(['day', 'near'])
    for slug, r in cand.iterrows():
        if room <= 0: break
        m = MARGIN[r.fair_src]
        for action, px in (('bid', np.floor((r.fair - m) / r.tick + 1e-9) * r.tick), ('ask', np.ceil((r.fair + m) / r.tick - 1e-9) * r.tick)):
            if room <= 0 or (slug, action) in open_keys: continue
            inside = (action == 'bid' and (pd.isna(r.bid) or px > r.bid + 1e-9) and (pd.isna(r.ask) or px < r.ask - 1e-9)) or \
                     (action == 'ask' and (pd.isna(r.ask) or px < r.ask - 1e-9) and (pd.isna(r.bid) or px > r.bid + 1e-9))
            if not inside or not (0.02 < px < 0.98): continue
            q = bbo(s, slug); time.sleep(0.6)
            if not q: continue
            st['orders'].append(dict(id=len(st['orders']) + 1, slug=slug, game=r.game, kind=r.kind, side=r.side, k=int(r.k), action=action, price=round(float(px), 4),
                                     fair_at_post=round(float(r.fair), 4), fair_src=r.fair_src, book_bid=None if pd.isna(r.bid) else float(r.bid), book_ask=None if pd.isna(r.ask) else float(r.ask),
                                     t_post=now, traded_at_post=q['traded'], status='open'))
            open_keys.add((slug, action)); room -= 1
    # --- summary
    O = pd.DataFrame(st['orders'])
    summ = dict(stamp=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), posted=len(O))
    if len(O):
        F = O[O.status == 'filled'].copy()
        summ.update(open=int((O.status == 'open').sum()), cancelled=int((O.status == 'cancelled').sum()), filled=len(F))
        if len(F):
            sg = np.where(F.action == 'bid', 1, -1)
            F['edge_fill'] = sg * (F.fair_at_fill - F.price); F['edge_now'] = sg * (F.fair_last - F.price)
            reb = REBATE * F.price * (1 - F.price)
            summ.update(avg_edge_at_fill=round(float(F.edge_fill.mean()), 4), avg_edge_latest=round(float(F.edge_now.mean()), 4),
                        paper_pnl=round(float(((F.edge_now + reb) * F.fill_size).sum()), 2), shares=float(F.fill_size.sum()))
    st['log'] = (st['log'] + [summ])[-2000:]; st['summary'] = summ
    json.dump(st, open(STATE, 'w'))
    return summ

if __name__ == '__main__':
    print(cycle())
