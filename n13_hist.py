"""N13, 2025 season: pregame bid/ask per prop rung from Kalshi's archive (one call per rung).
Random sample of games (seeded) because the archive only serves single markets. Appends to out/n13/rungs_2025.csv."""
import calendar, csv, json, os, random, re, sys, time
import requests
K = 'https://api.elections.kalshi.com/trade-api/v2'
SERIES = ('KXNFLRECYDS', 'KXNFLRSHYDS', 'KXNFLPASSYDS', 'KXNFLREC')
NGAMES = int(sys.argv[1]) if len(sys.argv) > 1 else 70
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
    cur = None
    while True:
        q = dict(series_ticker=ser, limit=1000, **({'cursor': cur} if cur else {}))
        j = get('/historical/markets', **q); ms = j.get('markets', [])
        for m in ms:
            code = m['event_ticker'].split('-')[1]
            if code.startswith('25') or code.startswith('26JAN') or code.startswith('26FEB'):
                if m.get('result') in ('yes', 'no') and code in kick: by.setdefault(code, []).append((ser, m))
        cur = j.get('cursor')
        if not cur or not ms: break
games = sorted(by); random.Random(13).shuffle(games); games = games[:NGAMES]
print(len(by), 'archived games with kickoffs;', len(games), 'sampled', flush=True)
os.makedirs('out/n13', exist_ok=True)
fn = 'out/n13/rungs_2025.csv'
done = set()
if os.path.exists(fn): done = {r['ticker'] for r in csv.DictReader(open(fn))}
f = open(fn, 'a', newline=''); w = csv.writer(f)
if not done: w.writerow(['series', 'event', 'ticker', 'player', 'thr', 'result', 'bid', 'ask', 'last_vol', 'kickoff'])
for code in games:
    k0 = kick[code]
    for ser, m in by[code]:
        if time.time() > STOP: print('time limit'); f.close(); sys.exit(0)
        if m['ticker'] in done: continue
        C = get(f'/historical/markets/{m["ticker"]}/candlesticks', start_ts=k0 - 900, end_ts=k0, period_interval=1).get('candlesticks', [])
        if not C: continue
        c = C[-1]
        try: b = float(c['yes_bid'].get('close_dollars') or c['yes_bid'].get('close')); a = float(c['yes_ask'].get('close_dollars') or c['yes_ask'].get('close'))
        except Exception: continue
        thr = re.search(r'-(\d+)$', m['ticker'])
        w.writerow([ser, m['event_ticker'], m['ticker'], (m.get('yes_sub_title') or '').split(':')[0], thr.group(1) if thr else '', m['result'], b, a, c.get('volume_fp', c.get('volume')), k0])
    f.flush(); print(code, 'done', flush=True)
f.close()
