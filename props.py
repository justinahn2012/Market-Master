#!/usr/bin/env python3
"""Player-prop fair values for Polymarket US, using Kalshi as the price reference (N13, 2026-12-04).

Polymarket US prop books are 8-18c wide; Kalshi's are 2-4c and agree with US where both are tight.
Fair = Kalshi mid, shaded down for the over bias measured in N13 (both seasons pooled): from 40c up, overs
hit 1-3 points less often than priced. Writes out/props.json (rows like derivs.json) for the paper bot.
Rungs need a Kalshi spread <= 4c, and the margin is max(3c, Kalshi spread).
"""
import json, os, re, time
import pandas as pd, requests

HERE = os.path.dirname(os.path.abspath(__file__))
K = 'https://api.elections.kalshi.com/trade-api/v2'
GW = 'https://gateway.polymarket.us/v1'
SERIES = {'KXNFLRECYDS': 'recyd', 'KXNFLRSHYDS': 'ryd', 'KXNFLPASSYDS': 'pyd', 'KXNFLREC': 'rec'}
# over bias by Kalshi mid band: hit rate minus price, both seasons pooled by rung count (N13: 2026 season 134 games,
# 2025 sample 70 games; same direction in both, significant only in 2026). >=90c dropped: 2026 only, 239 rungs.
BIAS = [(0.40, 0.60, -0.017), (0.60, 0.75, -0.028), (0.75, 0.90, -0.011)]
MAX_KSPREAD = 0.04


def kget(s, p, **q):
    for i in range(8):
        time.sleep(0.3)
        r = s.get(K + p, params=q, timeout=40)
        if r.status_code == 429: time.sleep(2 * (i + 1)); continue
        r.raise_for_status(); return r.json()
    return {}


def code(name):
    w = name.replace('.', '').replace("'", '').split()
    w = [x for x in w if x.lower() not in ('jr', 'sr', 'ii', 'iii', 'iv')]
    return (w[0][:3] + w[-1][:3]).lower() if len(w) >= 2 else None


def shade(m):
    for lo, hi, b in BIAS:
        if lo <= m < hi: return b
    return 0.0


def run():
    s = requests.Session()
    scan = json.load(open(os.path.join(HERE, 'out', 'nfl_scan.json')))
    games = {}
    for r in scan['rows']:
        m = re.match(r'[a-z]+-nfl-([a-z]+)-([a-z]+)-(\d{4}-\d\d-\d\d)', r['slug'])
        if m: games[(m.group(1), m.group(2), m.group(3))] = r['game']
    dates = sorted({k[2] for k in games})
    # Polymarket US prop rungs for the scanned game dates
    us = {}; off = 0
    while off < 80000:
        ms = s.get(f'{GW}/markets?limit=500&offset={off}&closed=false&active=true', timeout=40).json().get('markets', [])
        if not ms: break
        off += len(ms)
        for m in ms:
            g = re.match(r'astatc-nfl-([a-z]+)-([a-z]+)-(\d{4}-\d\d-\d\d)-(recyd|ryd|pyd|rec)-([a-z]+)-gte(\d+)$', m['slug'])
            if not g or g.group(3) not in dates: continue
            q = lambda k: (m.get(k) or {}).get('value')
            us[(g.group(4), g.group(5), int(g.group(6)), g.group(3))] = dict(slug=m['slug'], teams=g.groups()[:3],
                bid=float(q('bestBidQuote')) if q('bestBidQuote') else None, ask=float(q('bestAskQuote')) if q('bestAskQuote') else None)
    rows = []
    for ser, st in SERIES.items():
        ms, cur = [], None
        while True:
            j = kget(s, '/markets', series_ticker=ser, status='open', limit=1000, **({'cursor': cur} if cur else {}))
            ms += j.get('markets', []); cur = j.get('cursor')
            if not cur or not j.get('markets'): break
        info = {m['ticker']: m for m in ms}; tick = list(info)
        for i in range(0, len(tick), 100):
            for o in kget(s, '/markets/orderbooks', tickers=tick[i:i + 100]).get('orderbooks', []):
                m = info[o['ticker']]; b = o.get('orderbook_fp') or o.get('orderbook') or {}
                yb, nb = b.get('yes_dollars') or [], b.get('no_dollars') or []
                if not yb or not nb: continue
                kb, ka = float(yb[-1][0]), 1 - float(nb[-1][0])
                if ka - kb > MAX_KSPREAD: continue
                c = code((m.get('yes_sub_title') or '').split(':')[0]); thr = re.search(r'-(\d+)$', o['ticker'])
                if not c or not thr: continue
                for d in dates:
                    u = us.get((st, c, int(thr.group(1)), d))
                    if not u: continue
                    g = games.get(u['teams'])
                    if not g: continue
                    km = (kb + ka) / 2
                    rows.append(dict(slug=u['slug'], game=g, label=f'{st} {c} {thr.group(1)}+', kind='prop ' + st, fair=round(km + shade(km), 4),
                                     kalshi_bid=kb, kalshi_ask=ka, kalshi_ticker=o['ticker'], fair_src='kalshi', margin=max(0.03, ka - kb),
                                     bid=u['bid'], ask=u['ask'], tick=0.0025, group='prop'))
    out = dict(stamp=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), rows=rows, note='fair = Kalshi mid shaded for over bias (N13)')
    json.dump(out, open(os.path.join(HERE, 'out', 'props.json'), 'w'))
    D = pd.DataFrame(rows)
    if len(D):
        D['room'] = (D.ask - D.bid)
        print(f'{len(D)} prop rungs matched; median US spread {D.room.median():.3f}; rungs with >=6c room around fair: '
              f'{int(((D.fair - D.bid >= .03) & (D.ask - D.fair >= .03)).sum())}')
    else:
        print('no prop rungs matched')
    return out


if __name__ == '__main__':
    run()
