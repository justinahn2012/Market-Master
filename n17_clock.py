"""Fetch ESPN play period/clock/wallclock for the N11 games (for N17 without lookahead)."""
import glob, json, sys, os, requests
from concurrent.futures import ThreadPoolExecutor
E = 'https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary'
out = {}; s = requests.Session()
def one(f):
    g = json.load(open(f)); e = g.get('espn')
    if not e: return None
    try: sm = s.get(E, params={'event': e['id']}, timeout=30).json()
    except Exception: return None
    P = [(p.get('wallclock'), p.get('period', {}).get('number'), p.get('clock', {}).get('displayValue')) for d in sm.get('drives', {}).get('previous', []) for p in d.get('plays', [])]
    return g['event'], P
with ThreadPoolExecutor(6) as ex:
    for r in ex.map(one, glob.glob(f'{sys.argv[1]}/*.json')):
        if r: out[r[0]] = r[1]
json.dump(out, open(sys.argv[2], 'w')); print(len(out))
