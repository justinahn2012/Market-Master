"""N14 pull: hourly Kalshi bid/ask for one game-winner ticker per NFL game, 7 days before kickoff to kickoff."""
import glob, json, os, sys, time
import requests
K = 'https://api.elections.kalshi.com/trade-api/v2'
GAMES = json.load(open(sys.argv[1])); OUT = sys.argv[2]
kick = json.load(open('data/nfl_kickoffs.json'))
s = requests.Session()
def get(p, **q):
    for i in range(10):
        time.sleep(0.15)
        try: r = s.get(K + p, params=q, timeout=15)
        except requests.RequestException: time.sleep(5); continue
        if r.status_code == 429: time.sleep(3 * (i + 1)); continue
        if r.status_code == 404: return {}
        return r.json()
    return {}
res = {}
if os.path.exists(OUT): res = json.load(open(OUT))
for ev in sorted(GAMES):
    g = dict(GAMES[ev], event=ev); code = ev.split('-')[1]
    if code not in kick or g['event'] in res: continue
    k0 = kick[code]; q = dict(start_ts=k0 - 7 * 86400, end_ts=k0, period_interval=60)
    C = get(f'/series/KXNFLGAME/markets/{g["ticker"]}/candlesticks', **q).get('candlesticks') or get(f'/historical/markets/{g["ticker"]}/candlesticks', **q).get('candlesticks') or []
    bars = []
    for c in C:
        try:
            b, a = c['yes_bid'], c['yes_ask']
            bars.append((c['end_period_ts'], float(b.get('close_dollars') or b.get('close')), float(a.get('close_dollars') or a.get('close'))))
        except Exception: pass
    res[g['event']] = dict(ticker=g['ticker'], result=g['result'], kickoff=k0, bars=bars)
    print(g['event'], len(bars), flush=True)
    if len(res) % 25 == 0: json.dump(res, open(OUT, 'w'))
json.dump(res, open(OUT, 'w')); print('done', len(res))
