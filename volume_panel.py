#!/usr/bin/env python3
"""P1.4 volume timeline. Hourly: cumulative shares traded on a fixed panel of Polymarket US rungs per NFL game.

Panel (chosen once per game, then kept, so the timeline is comparable): moneyline; the 3 full-game spread rungs and
3 total rungs nearest 50c; 2 first-half spread, 2 first-half total, 1 first-quarter total; 1 full-game and 1 first-half
team-total rung per team (15 per game; about 7 minutes per hourly run at the exchange's rate limit).  Appends to out/volume/<league>_<ISO week>.csv.  Read-only.
"""
import csv, json, os, time
import numpy as np, pandas as pd, requests

HERE = os.path.dirname(os.path.abspath(__file__))
PUS = 'https://gateway.polymarket.us/v1'
PANEL = os.path.join(HERE, 'out', 'volume_panel_ids.json')
PICK = {'1h spread': 2, '1h total': 2, '1q total': 1}


def choose(scan, der):
    S = pd.DataFrame(scan['rows']); D = pd.DataFrame(der['rows'])
    panel = {}
    for g in S.game.unique():
        s = S[S.game == g].assign(d=lambda x: (x.fair - .5).abs())
        ids = [('win', s[s.kind == 'win'].slug.iloc[0])] if (s.kind == 'win').any() else []
        for kind, n in (('spread', 3), ('total', 3)):
            ids += [(kind, x) for x in s[s.kind == kind].nsmallest(n, 'd').slug]
        d = D[D.game == g].assign(d=lambda x: (x.fair - .5).abs())
        for lad, n in PICK.items():
            ids += [(lad, x) for x in d[d.ladder == lad].nsmallest(n, 'd').slug]
        for team in g.split('@'):
            ids += [('fg team total', x) for x in d[d.ladder == f'fg {team} points'].nsmallest(1, 'd').slug]
            ids += [('1h team total', x) for x in d[d.ladder == f'1h {team} points'].nsmallest(1, 'd').slug]
        start = s.start.iloc[0] if 'start' in s else None
        panel[g] = dict(start=start, rungs=ids)
    return panel


from pmus import bbo


def main():
    scan = json.load(open(os.path.join(HERE, 'out', 'nfl_scan.json')))
    der = json.load(open(os.path.join(HERE, 'out', 'derivs.json')))
    panel = json.load(open(PANEL)) if os.path.exists(PANEL) else {}
    new = choose(scan, der)
    for g, v in new.items():
        if g not in panel: panel[g] = v                      # keep an existing game's panel fixed
    now = time.time()
    live = {}
    for g, v in panel.items():
        st = pd.Timestamp(v['start']).timestamp() if v.get('start') else None
        if st is None or now < st + 5 * 3600: live[g] = v      # stop sampling ~5h after kickoff
    json.dump({**{g: v for g, v in panel.items() if g in live or (v.get('start') and now - pd.Timestamp(v['start']).timestamp() < 14 * 86400)}}, open(PANEL, 'w'))
    s = requests.Session()
    os.makedirs(os.path.join(HERE, 'out', 'volume'), exist_ok=True)
    path = os.path.join(HERE, 'out', 'volume', time.strftime('nfl_%G-W%V.csv', time.gmtime()))
    newfile = not os.path.exists(path)
    n = 0
    with open(path, 'a', newline='') as f:
        w = csv.writer(f)
        if newfile: w.writerow(['t', 'game', 'family', 'slug', 'hours_to_kick', 'traded', 'oi', 'bid', 'ask'])
        for g, v in live.items():
            st = pd.Timestamp(v['start']).timestamp() if v.get('start') else np.nan
            for fam, slug in v['rungs']:
                q = bbo(s, slug)
                if not q: continue
                w.writerow([int(now), g, fam, slug, round((st - now) / 3600, 2), q['traded'], q['oi'], q['bid'], q['ask']]); n += 1
    # dashboard summary: per family, median shares traded and median added over the last 24h
    try:
        import glob as _g
        V = pd.concat(pd.read_csv(f) for f in sorted(_g.glob(os.path.join(HERE, 'out', 'volume', '*.csv'))))
        last = V.sort_values('t').groupby('slug').tail(1).set_index('slug')
        old = V[V.t <= now - 86400].sort_values('t').groupby('slug').tail(1).set_index('slug').traded
        last['last24'] = last.traded - old.reindex(last.index).fillna(V.sort_values('t').groupby('slug').head(1).set_index('slug').traded.reindex(last.index))
        rows = [dict(family=f, rungs=int(len(d)), traded=float(d.traded.median()), last24=float(d.last24.median())) for f, d in last.groupby('family')]
        json.dump(dict(stamp=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), rows=rows), open(os.path.join(HERE, 'out', 'volume_summary.json'), 'w'))
    except Exception as e:
        print('summary failed:', e)
    print(f'{n} rungs sampled across {len(live)} games -> {os.path.relpath(path, HERE)}')


if __name__ == '__main__':
    main()
