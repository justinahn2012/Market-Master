"""N13d: pregame Kalshi trades on NFL prop rungs (2026 season sample) -> out/n13/trades_2026.csv"""
import csv, json, os, random, sys, time
import requests
K = 'https://api.elections.kalshi.com/trade-api/v2'
SERIES = ('KXNFLRECYDS', 'KXNFLRSHYDS', 'KXNFLPASSYDS', 'KXNFLREC')
NG = int(sys.argv[1]) if len(sys.argv) > 1 else 60
STOP = time.time() + float(sys.argv[2] if len(sys.argv) > 2 else 320) * 60
kick = json.load(open('data/nfl_kickoffs.json'))
s = requests.Session()
def get(p, **q):
    for i in range(12):
        time.sleep(0.35)
        try: r = s.get(K + p, params=q, timeout=40)
        except requests.RequestException: time.sleep(5); continue
        if r.status_code == 429: time.sleep(2 * (i + 1)); continue
        if r.status_code == 404: return {}
        r.raise_for_status(); return r.json()
    return {}
by = {}
for ser in SERIES:
    for ep in ('/markets', '/historical/markets'):
        cur = None
        while True:
            q = dict(series_ticker=ser, limit=1000, **({'cursor': cur} if cur else {}))
            if ep == '/markets': q['status'] = 'settled'
            j = get(ep, **q); ms = j.get('markets', [])
            for m in ms:
                code = m['event_ticker'].split('-')[1]
                if code[:2] == '26' and code[:5] not in ('26JAN', '26FEB') and code in kick and m.get('result') in ('yes', 'no'):
                    by.setdefault(code, {})[m['ticker']] = (ser, m)
            cur = j.get('cursor')
            if not cur or not ms: break
games = sorted(by); random.Random(31).shuffle(games); games = games[:NG]
print(len(by), 'games;', len(games), 'sampled', flush=True)
os.makedirs('out/n13', exist_ok=True)
fn = 'out/n13/trades_2026.csv'
done = set()
if os.path.exists(fn): done = {r['ticker'] for r in csv.DictReader(open(fn))}
f = open(fn, 'a', newline=''); w = csv.writer(f)
if not done: w.writerow(['series', 'event', 'ticker', 'result', 'kickoff', 'ts', 'yes_price', 'count', 'taker_side'])
for code in games:
    k0 = kick[code]
    for t, (ser, m) in by[code].items():
        if time.time() > STOP: print('time limit'); f.close(); sys.exit(0)
        if t in done: continue
        hist = m.get('close_time', '') < '2026-10-05'
        cur = None
        while True:
            q = dict(ticker=t, limit=1000, max_ts=k0, **({'cursor': cur} if cur else {}))
            j = get('/historical/trades' if hist else '/markets/trades', **q)
            for x in j.get('trades', []):
                w.writerow([ser, m['event_ticker'], t, m['result'], k0, x['created_time'], x.get('yes_price_dollars') or x.get('yes_price'), x.get('count_fp') or x.get('count'), x['taker_side']])
            cur = j.get('cursor')
            if not cur or not j.get('trades'): break
    f.flush(); print(code, 'done', flush=True)
f.close()
