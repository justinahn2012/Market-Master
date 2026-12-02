"""N11 data pull: Kalshi 1-minute bid/ask candles for every settled NFL game-winner market
(live + historical archive, Aug 2025 onward) and ESPN per-play home win probability."""
import calendar, json, os, sys, time
from datetime import datetime, timedelta, timezone
import requests
K = 'https://api.elections.kalshi.com/trade-api/v2'
E = 'https://site.api.espn.com/apis/site/v2/sports/football/nfl'
OUT = sys.argv[1] if len(sys.argv) > 1 else 'data/n11'
os.makedirs(OUT, exist_ok=True)
s = requests.Session()
ALIAS = {'WSH': 'WAS', 'LAR': 'LA', 'JAX': 'JAC'}


def kget(path, **p):
    for i in range(10):
        time.sleep(0.6)
        r = s.get(K + path, params=p, timeout=40)
        if r.status_code == 429: time.sleep(3 + 3 * i); continue
        r.raise_for_status(); return r.json()
    raise RuntimeError('kalshi 429')


def markets(path):
    ms, cur = [], None
    while True:
        r = kget(path, series_ticker='KXNFLGAME', limit=1000, **({'cursor': cur} if cur else {}))
        ms += [dict(m, _hist=path.startswith('/historical')) for m in r.get('markets', [])]; cur = r.get('cursor')
        if not cur: return ms


ms = []
cur = None
while True:
    r = kget('/markets', series_ticker='KXNFLGAME', status='settled', limit=1000, **({'cursor': cur} if cur else {}))
    ms += [dict(m, _hist=False) for m in r.get('markets', [])]; cur = r.get('cursor')
    if not cur: break
ms += markets('/historical/markets')
games = {}
for m in ms:
    if m.get('result') in ('yes', 'no'): games.setdefault(m['event_ticker'], []).append(m)
print(len(games), 'games', flush=True)
sbcache = {}


def scoreboard(day):
    if day not in sbcache:
        sbcache[day] = s.get(f'{E}/scoreboard', params={'dates': day}, timeout=30).json().get('events', [])
    return sbcache[day]


done = set(f[:-5] for f in os.listdir(OUT) if f.endswith('.json'))
for ev, mm in sorted(games.items()):
    if ev in done: continue
    m = sorted(mm, key=lambda x: x['ticker'])[0]
    end = calendar.timegm(time.strptime(m['close_time'][:19], '%Y-%m-%dT%H:%M:%S'))
    path = (f'/historical/markets/{m["ticker"]}/candlesticks' if m['_hist'] else f'/series/KXNFLGAME/markets/{m["ticker"]}/candlesticks')
    try:
        C = kget(path, start_ts=end - 6 * 3600, end_ts=end + 60, period_interval=1).get('candlesticks', [])
    except Exception as e:
        print(ev, 'candles failed', e, flush=True); continue
    bars = []
    for c in C:
        try:
            b, a = c['yes_bid'], c['yes_ask']
            bars.append((c['end_period_ts'], float(b.get('close_dollars', b.get('close'))), float(a.get('close_dollars', a.get('close'))),
                         float(c.get('volume_fp') or c.get('volume') or 0)))
        except Exception: pass
    code = ev.split('-')[-1][7:]
    espn = None
    ct = datetime.fromtimestamp(end, timezone.utc)
    for d in (ct - timedelta(hours=10), ct - timedelta(hours=30), ct):
        for e in scoreboard(d.strftime('%Y%m%d')):
            ab = [c['team']['abbreviation'] for c in e['competitions'][0]['competitors']]
            if all((a in code) or (ALIAS.get(a, a) in code) for a in ab): espn = e; break
        if espn: break
    rec = dict(event=ev, ticker=m['ticker'], result=m['result'], yes_team=m.get('yes_sub_title'), close=end, bars=bars)
    if espn:
        sm = s.get(f'{E}/summary', params={'event': espn['id']}, timeout=30).json()
        comp = espn['competitions'][0]['competitors']
        h = [c for c in comp if c['homeAway'] == 'home'][0]
        rec['espn'] = dict(id=espn['id'], home=h['team']['abbreviation'], home_name=h['team']['displayName'],
                           season_type=espn.get('season', {}).get('type'),
                           wp=[(w['playId'], w['homeWinPercentage']) for w in sm.get('winprobability', [])],
                           plays=[(p['id'], p.get('wallclock')) for d in sm.get('drives', {}).get('previous', []) for p in d.get('plays', [])])
    json.dump(rec, open(f'{OUT}/{ev}.json', 'w'))
    print(ev, len(bars), 'bars', 'espn' if espn else 'NO ESPN', flush=True)
