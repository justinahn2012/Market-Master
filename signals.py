#!/usr/bin/env python3
"""Slow signals for this week's NFL games -> out/signals.json

  wind      : forecast sustained wind at kickoff for outdoor games (backtest with game-file wind: unders ~56-57% at 15+ mph;
              with independent ERA5 wind: ~55-56%)
  rain      : forecast rain (mm, kickoff to +3h). ERA5 backtest: unders 58% (1999-2014) / 67% (2015-2026) at 2mm+; forward test N10
  momentum  : moneyline move between 72h and 24h before kickoff (backtest: 2c+ moves continued ~0.9c in the last 24h)
"""
import json, os, re, time, datetime as dt
import numpy as np, pandas as pd, requests

HERE = os.path.dirname(os.path.abspath(__file__))
STADIUM = {  # outdoor stadiums: lat, lon
    'BAL00': (39.278, -76.623), 'BOS00': (42.091, -71.264), 'BUF00': (42.774, -78.787), 'CAR00': (35.226, -80.853), 'CHI98': (41.862, -87.617),
    'CIN00': (39.095, -84.516), 'CLE00': (41.506, -81.699), 'DEN00': (39.744, -105.020), 'GNB00': (44.501, -88.062), 'JAX00': (30.324, -81.637),
    'KAN00': (39.049, -94.484), 'MIA00': (25.958, -80.239), 'NAS00': (36.166, -86.771), 'NYC01': (40.813, -74.074), 'PHI00': (39.901, -75.167),
    'PIT00': (40.447, -80.016), 'SEA00': (47.595, -122.332), 'SFO01': (37.403, -121.970), 'TAM00': (27.976, -82.503), 'WAS00': (38.908, -76.864)}
SLUG = {'LA': 'la', 'LAC': 'lac', 'LV': 'lv', 'NE': 'ne', 'NO': 'no', 'NYG': 'nyg', 'NYJ': 'nyj', 'SF': 'sf', 'TB': 'tb', 'GB': 'gb', 'KC': 'kc', 'JAX': 'jax', 'WAS': 'was'}
sl = lambda t: SLUG.get(t, t.lower())


def schedule(days=8):
    """upcoming games from the nflverse schedule file (kickoff times are US Eastern)"""
    try:
        g = pd.read_csv('https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv')
        g.to_csv(os.path.join(HERE, 'data', 'games.csv'), index=False)
    except Exception:
        g = pd.read_csv(os.path.join(HERE, 'data', 'games.csv'))
    g = g[g.result.isna()].copy()
    g['kick'] = pd.to_datetime(g.gameday + ' ' + g.gametime).dt.tz_localize('America/New_York').dt.tz_convert('UTC')
    now = pd.Timestamp.now(tz='UTC')
    return g[(g.kick > now - pd.Timedelta(hours=4)) & (g.kick < now + pd.Timedelta(days=days))]


def wind(g, s):
    out = []
    for r in g.itertuples():
        game = f'{sl(r.away_team)}@{sl(r.home_team)}'
        base = dict(game=game, kick=r.kick.isoformat(), stadium=r.stadium, roof=r.roof if isinstance(r.roof, str) else 'retractable')
        if r.roof != 'outdoors' or r.stadium_id not in STADIUM:
            out.append(dict(base, outdoor=False)); continue
        la, lo = STADIUM[r.stadium_id]
        try:
            j = None
            for a in range(3):
                try:
                    j = s.get('https://api.open-meteo.com/v1/forecast', params=dict(latitude=la, longitude=lo, hourly='wind_speed_10m,wind_gusts_10m,wind_direction_10m,temperature_2m,precipitation_probability,precipitation',
                              wind_speed_unit='mph', temperature_unit='fahrenheit', forecast_days=10, timezone='UTC'), timeout=45).json()['hourly']
                    break
                except Exception:
                    if a == 2: raise
                    time.sleep(5 * (a + 1))
            t = pd.to_datetime(j['time']).tz_localize('UTC')
            m = (t >= r.kick.floor('h')) & (t <= r.kick.floor('h') + pd.Timedelta(hours=3))
            if not m.any(): out.append(dict(base, outdoor=True)); continue
            w = float(np.mean(np.array(j['wind_speed_10m'])[m])); gst = float(np.max(np.array(j['wind_gusts_10m'])[m]))
            out.append(dict(base, outdoor=True, wind=round(w, 1), gust=round(gst, 1), temp=round(float(np.mean(np.array(j['temperature_2m'])[m])), 0),
                            precip=int(np.max(np.array(j['precipitation_probability'])[m]) if j.get('precipitation_probability') else 0),
                            rain_mm=round(float(np.nansum(np.array(j['precipitation'], dtype=float)[m])), 1),
                            dir=round(float(np.degrees(np.arctan2(np.mean(np.sin(np.radians(np.array(j['wind_direction_10m'])[m]))), np.mean(np.cos(np.radians(np.array(j['wind_direction_10m'])[m])))))) % 360),
                            level='strong' if (w >= 15 or float(np.nansum(np.array(j['precipitation'], dtype=float)[m])) >= 2) else 'watch' if (w >= 12 or float(np.nansum(np.array(j['precipitation'], dtype=float)[m])) >= 1) else 'calm', book_total=None if pd.isna(r.total_line) else float(r.total_line)))
        except Exception as e:
            out.append(dict(base, outdoor=True, error=str(e)[:80]))
        time.sleep(0.3)
    return out


def momentum(g, s):
    ev = []
    for off in (0, 50, 100):
        d = s.get(f'https://gamma-api.polymarket.com/events?series_id=12185&closed=false&limit=50&offset={off}', timeout=30).json()
        if not d: break
        ev += d
    tok = {}
    for e in ev:
        m = re.fullmatch(r'nfl-([a-z]+)-([a-z]+)-\d{4}-\d\d-\d\d', e['slug'])
        ml = [x for x in e['markets'] if x.get('sportsMarketType') == 'moneyline']
        if m and ml: tok[f'{m.group(1)}@{m.group(2)}'] = json.loads(ml[0]['clobTokenIds'])[0]
    out = []; now = time.time()
    for r in g.itertuples():
        game = f'{sl(r.away_team)}@{sl(r.home_team)}'; k = int(r.kick.timestamp())
        if game not in tok: continue
        h = s.get('https://clob.polymarket.com/prices-history', params=dict(market=tok[game], startTs=k - 7 * 86400, endTs=int(now), fidelity=60), timeout=20).json().get('history', [])
        if not h: continue
        h = pd.DataFrame(h)
        at = lambda ts: float(h[h.t <= ts].p.iloc[-1]) if (h.t <= ts).any() else None
        p72 = at(k - 72 * 3600) if now >= k - 72 * 3600 else None
        p24 = at(k - 24 * 3600) if now >= k - 24 * 3600 else None
        cur = float(h.p.iloc[-1])
        hrs = (k - now) / 3600
        rec = dict(game=game, hours_to_kick=round(hrs, 1), away_now=cur, away_72h=p72, away_24h=p24)
        if p72 is not None:
            ref = p24 if p24 is not None else cur
            mv = ref - p72
            rec.update(move=round(mv, 3), stage='in window (last 24h)' if p24 is not None else 'building (before 24h mark)',
                       signal=None if abs(mv) < 0.02 else ('away' if mv > 0 else 'home'))
        else:
            rec.update(move=None, stage='too early (more than 72h out)', signal=None)
        out.append(rec)
    return out


if __name__ == '__main__':
    os.makedirs(os.path.join(HERE, 'out'), exist_ok=True)
    s = requests.Session(); g = schedule()
    W = wind(g, s); M = momentum(g, s)
    # P1.5 forecast log: every hourly forecast with the market's main total at that moment, to test wind on forecasts later
    import csv
    try: fits = json.load(open(os.path.join(HERE, 'out', 'nfl_scan.json')))['fits']
    except Exception: fits = {}
    path = os.path.join(HERE, 'out', 'forecast_log.csv'); new = not os.path.exists(path)
    with open(path, 'a', newline='') as f:
        cw = csv.writer(f)
        if new: cw.writerow(['t', 'game', 'kick', 'hours_to_kick', 'wind', 'gust', 'dir', 'temp', 'precip', 'market_total', 'book_total', 'rain_mm'])
        now = time.time()
        for w in W:
            if not w.get('outdoor') or 'wind' not in w: continue
            hrs = round((pd.Timestamp(w['kick']).timestamp() - now) / 3600, 2)
            cw.writerow([int(now), w['game'], w['kick'], hrs, w['wind'], w['gust'], w.get('dir'), w['temp'], w['precip'], fits.get(w['game'], {}).get('total'), w.get('book_total'), w.get('rain_mm')])
    json.dump(dict(stamp=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), wind=W, momentum=M), open(os.path.join(HERE, 'out', 'signals.json'), 'w'))
    print('WIND (outdoor games)')
    for w in W:
        if w.get('outdoor') and 'wind' in w: print(f"  {w['game']:9s} {w['kick'][:16]}  wind {w['wind']:4.1f} mph  gust {w['gust']:4.1f}  {w['temp']:.0f}F  rain {w['precip']}%  -> {w['level']}")
    print('MOMENTUM (away-team price)')
    for m in M: print(' ', m)
