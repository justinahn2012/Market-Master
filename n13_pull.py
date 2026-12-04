"""N13 data pull: pregame bid/ask for every settled Kalshi NFL player-prop rung, with results.
One call per series per game (event candlesticks), 1-minute candles in the 15 minutes before kickoff.
Kickoff = first play wallclock from the N11 ESPN files (data/n11). Writes data/n13/rungs.csv."""
import calendar, csv, glob, json, os, re, sys, time
from datetime import datetime
import requests
K = 'https://api.elections.kalshi.com/trade-api/v2'
N11 = sys.argv[1] if len(sys.argv) > 1 else 'data/n11'
OUT = sys.argv[2] if len(sys.argv) > 2 else 'data/n13'
SERIES = ('KXNFLRECYDS', 'KXNFLRSHYDS', 'KXNFLPASSYDS', 'KXNFLREC')
os.makedirs(OUT, exist_ok=True)
s = requests.Session()


def get(p, **q):
    for i in range(12):
        time.sleep(0.45)
        try:
            r = s.get(K + p, params=q, timeout=40)
        except requests.RequestException:
            time.sleep(5); continue
        if r.status_code == 429: time.sleep(3 * (i + 1)); continue
        if r.status_code == 404: return {}
        r.raise_for_status(); return r.json()
    return {}


kick = {}
for f in glob.glob(f'{N11}/*.json'):
    g = json.load(open(f)); e = g.get('espn')
    if not e: continue
    w = [p[1] for p in e['plays'] if p[1]]
    if w: kick[g['event'].split('-')[1]] = min(datetime.fromisoformat(x.replace('Z', '+00:00')).timestamp() for x in w)
print(len(kick), 'kickoffs', flush=True)

fn = f'{OUT}/rungs.csv'
done = set()
if os.path.exists(fn):
    done = {(r['series'], r['event']) for r in csv.DictReader(open(fn))}
w = csv.writer(open(fn, 'a', newline=''))
if not done: w.writerow(['series', 'event', 'ticker', 'player', 'thr', 'result', 'bid', 'ask', 'last_vol', 'kickoff'])
for ser in SERIES:
    ms = []
    for ep in ('/markets', '/historical/markets'):
        cur = None
        while True:
            q = dict(series_ticker=ser, limit=1000)
            if ep == '/markets': q['status'] = 'settled'
            if cur: q['cursor'] = cur
            j = get(ep, **q); ms += j.get('markets', []); cur = j.get('cursor')
            if not cur or not j.get('markets'): break
    ev = {}
    for m in ms:
        if m.get('result') in ('yes', 'no'): ev.setdefault(m['event_ticker'], []).append(m)
    print(ser, len(ms), 'markets', len(ev), 'games', flush=True)
    for e_t, mm in sorted(ev.items()):
        if (ser, e_t) in done: continue
        code = e_t.split('-')[1]
        if code not in kick: continue
        k0 = int(kick[code])
        j = get(f'/series/{ser}/events/{e_t}/candlesticks', start_ts=k0 - 900, end_ts=k0, period_interval=1)
        res = {m['ticker']: m for m in mm}
        n = 0
        for t, C in zip(j.get('market_candlesticks') and j.get('market_tickers') or [], j.get('market_candlesticks') or []):
            if t not in res or not C: continue
            c = C[-1]
            try:
                b = float(c['yes_bid'].get('close_dollars', c['yes_bid'].get('close'))); a = float(c['yes_ask'].get('close_dollars', c['yes_ask'].get('close')))
            except Exception:
                continue
            m = res[t]; thr = re.search(r'-(\d+)$', t)
            w.writerow([ser, e_t, t, (m.get('yes_sub_title') or '').split(':')[0], thr.group(1) if thr else '', m['result'], b, a, c.get('volume_fp', c.get('volume')), k0]); n += 1
        print(e_t, n, flush=True)
