"""N15 pull: trades on settled Kalshi combo (parlay) markets -> CSV.
Random sample of settled markets with volume from the NFL single-game and multi-game sports combo series."""
import csv, os, random, sys, time
import requests
K = 'https://api.elections.kalshi.com/trade-api/v2'
OUT = sys.argv[1]; NS = int(sys.argv[2]) if len(sys.argv) > 2 else 4000
SERIES = ('KXMVENFLSINGLEGAME', 'KXMVESPORTSMULTIGAMEEXTENDED', 'KXMVECROSSCATEGORY')
s = requests.Session()
def get(p, **q):
    for i in range(10):
        time.sleep(0.15)
        try: r = s.get(K + p, params=q, timeout=20)
        except requests.RequestException: time.sleep(5); continue
        if r.status_code == 429: time.sleep(2 * (i + 1)); continue
        if r.status_code == 404: return {}
        return r.json()
    return {}
ms = []
for ser in SERIES:
    for ep in ('/markets', '/historical/markets'):
        cur = None; pages = 0
        while pages < 60:
            q = dict(series_ticker=ser, limit=1000, **({'cursor': cur} if cur else {}))
            if ep == '/markets': q['status'] = 'settled'
            j = get(ep, **q); B = j.get('markets', []); pages += 1
            ms += [dict(m, _ser=ser, _hist=ep.startswith('/hist')) for m in B if m.get('result') in ('yes', 'no') and float(m.get('volume_fp') or 0) > 0]
            cur = j.get('cursor')
            if not cur or not B: break
        print(ser, ep, len(ms), flush=True)
random.Random(15).shuffle(ms); ms = ms[:NS]
f = open(OUT, 'w', newline=''); w = csv.writer(f)
w.writerow(['series', 'ticker', 'close_time', 'result', 'legs', 'ts', 'yes_price', 'count', 'taker_side'])
for i, m in enumerate(ms):
    legs = len(m.get('mve_selected_legs') or []) or (m.get('title', '').count(',') + 1)
    cur = None
    while True:
        q = dict(ticker=m['ticker'], limit=1000, **({'cursor': cur} if cur else {}))
        j = get('/historical/trades' if m['_hist'] else '/markets/trades', **q)
        for x in j.get('trades', []):
            w.writerow([m['_ser'], m['ticker'], m['close_time'], m['result'], legs, x['created_time'], x.get('yes_price_dollars'), x.get('count_fp'), x.get('taker_side')])
        cur = j.get('cursor')
        if not cur or not j.get('trades'): break
    if i % 200 == 0: f.flush(); print(i, flush=True)
f.close(); print('done')
