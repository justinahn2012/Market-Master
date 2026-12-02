#!/usr/bin/env python3
"""Three-exchange top-of-book recorder.

Polls Polymarket US, Polymarket (international) and Kalshi about once a second for the
same set of games and appends one compact JSON line per quote to a .jsonl file.
Also logs live scores from ESPN so price moves can be tied to game events.

usage: python3 recorder.py --league nba --date 2026-12-01 --minutes 240 --out rec/
Only public, read-only market data is used. No account, no orders.
"""
import argparse, json, os, re, threading, time
import requests

KALSHI = 'https://api.elections.kalshi.com/trade-api/v2'
PUS = 'https://gateway.polymarket.us/v1'
GAMMA = 'https://gamma-api.polymarket.com'
CLOB = 'https://clob.polymarket.com'
LEAGUES = {  # league -> (kalshi series, polymarket-intl series id, polymarket-us slug league, espn path)
    'nba': ('KXNBAGAME', '10345', 'nba', 'basketball/nba'),
    'nfl': ('KXNFLGAME', '12185', 'nfl', 'football/nfl'),
    'nhl': ('KXNHLGAME', '10346', 'nhl', 'hockey/nhl'),
}
# each exchange spells some teams differently; map everything to one code
ALIAS = {'nba': {'ny': 'nyk', 'gs': 'gsw', 'pho': 'phx', 'sa': 'sas', 'no': 'nop', 'wsh': 'was', 'uth': 'uta', 'utah': 'uta', 'bk': 'bkn'},
         'nfl': {'jac': 'jax', 'lar': 'la', 'wsh': 'was'},
         'nhl': {'cal': 'cgy', 'las': 'vgk', 'lak': 'la', 'mon': 'mtl', 'wsh': 'was', 'nj': 'njd', 'sj': 'sjs', 'tb': 'tbl'}}
MON = {'JAN': 1, 'FEB': 2, 'MAR': 3, 'APR': 4, 'MAY': 5, 'JUN': 6, 'JUL': 7, 'AUG': 8, 'SEP': 9, 'OCT': 10, 'NOV': 11, 'DEC': 12}


class Recorder:
    def __init__(self, league, date, out):
        self.league, self.date = league, date
        self.kser, self.pser, self.usl, self.espn = LEAGUES[league]
        self.alias = ALIAS.get(league, {})
        os.makedirs(out, exist_ok=True)
        self.path = os.path.join(out, f"{league}_{date}_{time.strftime('%H%M', time.gmtime())}.jsonl")   # start time (UTC) keeps same-day windows apart
        self.f = open(self.path, 'a', buffering=1)
        self.lock = threading.Lock()
        self.stop = False
        self.stats = {'us': 0, 'intl': 0, 'kalshi': 0, 'score': 0, 'err': 0}

    def norm(self, c):
        c = c.lower()
        return self.alias.get(c, c)

    def write(self, rec):
        with self.lock:
            self.f.write(json.dumps(rec, separators=(',', ':')) + '\n')

    # ---------- discovery: find the same games on all three exchanges ----------
    def discover(self):
        s = requests.Session()
        y, mo, d = self.date.split('-')
        games = {}
        # Polymarket US: slug aec-<league>-<away>-<home>-<date>, quote is for the away team ("long" side)
        off = 0
        pat = re.compile(rf'aec-{self.usl}-([a-z0-9]+)-([a-z0-9]+)-{self.date}$')
        while off < 80000:
            ms = s.get(f'{PUS}/markets?limit=500&offset={off}&closed=false&active=true', timeout=30).json().get('markets', [])
            if not ms: break
            for m in ms:
                g = pat.match(m['slug'])
                if g:
                    a, h = self.norm(g.group(1)), self.norm(g.group(2))
                    games.setdefault((a, h), {})['us'] = m['slug']
            off += len(ms)
        # Polymarket international: slug <league>-<away>-<home>-<date>; token0 = away team
        ev = s.get(f'{GAMMA}/events?series_id={self.pser}&closed=false&limit=200', timeout=30).json()
        import datetime as _dt
        nxt = (_dt.date.fromisoformat(self.date) + _dt.timedelta(days=1)).isoformat()   # night games are sometimes filed under the UTC date
        for e in ev:
            g = re.fullmatch(rf'{self.league}-([a-z0-9]+)-([a-z0-9]+)-({self.date}|{nxt})', e['slug'])
            if not g: continue
            ml = [m for m in e['markets'] if m.get('sportsMarketType') == 'moneyline']
            if not ml: continue
            a, h = self.norm(g.group(1)), self.norm(g.group(2))
            if (a, h) not in games: continue          # only games already found for this date
            games[(a, h)]['intl'] = json.loads(ml[0]['clobTokenIds'])[0]
        # Kalshi: ticker <series>-<yy><MON><dd><AWAY><HOME>-<TEAM>; we track the away team's YES contract
        tag = f'{y[2:]}{[k for k, v in MON.items() if v == int(mo)][0]}{d}'
        ms = []
        for _ in range(6):
            r = s.get(f'{KALSHI}/markets?series_ticker={self.kser}&status=open&limit=1000', timeout=30)
            if r.status_code == 200: ms = r.json().get('markets', []); break
            time.sleep(3)
        for m in ms:
            p = m['ticker'].split('-')
            if not p[1].startswith(tag): continue
            teams, team = p[1][len(tag):], self.norm(p[2])
            for (a, h), g in games.items():
                cands = {x.upper() for x in (a, h)} | {k.upper() for k, v in self.alias.items() if v in (a, h)}
                if any(teams == x + z for x in cands for z in cands) and team == a:
                    g['kalshi'] = m['ticker']
        self.games = {k: v for k, v in games.items() if len(v) >= 2}
        self.write({'t': time.time(), 'v': 'meta', 'games': {f'{a}@{h}': v for (a, h), v in self.games.items()}})
        return self.games

    # ---------- pollers ----------
    def loop(self, name, fn, interval):
        s = requests.Session()
        while not self.stop:
            t0 = time.time()
            try:
                wait = fn(s) or 0
            except Exception as e:
                self.stats['err'] += 1; wait = 1
            time.sleep(max(0.0, interval - (time.time() - t0)) + wait)

    def poll_us(self, s):
        # Polymarket US public data is served through a 30-second cache. One call covers every game;
        # 'age' is how old the snapshot already was when we received it. Real-time needs an account API key.
        t0 = time.time()
        sl = {g['us']: k for k, g in self.games.items() if 'us' in g}
        r = s.get(f'{PUS}/markets?' + '&'.join('slug=' + x for x in sl), timeout=8)
        if r.status_code != 200: return 2
        age = int(r.headers.get('Age', 0)); now = time.time()
        for m in r.json().get('markets', []):
            k = sl.get(m['slug'])
            if not k: continue
            q = lambda x: float(m[x]['value']) if m.get(x) and m[x].get('value') not in (None, '') else None
            self.write({'t': round(now, 3), 'rt': round(now - t0, 3), 'v': 'us', 'g': f'{k[0]}@{k[1]}', 'b': q('bestBidQuote'), 'a': q('bestAskQuote'),
                        'age': age, 'st': (m.get('ep3Status') or '')})
        self.stats['us'] += 1

    def poll_intl(self, s):
        t0 = time.time()
        toks = {g['intl']: k for k, g in self.games.items() if 'intl' in g}
        r = s.post(f'{CLOB}/books', json=[{'token_id': t} for t in toks], timeout=5).json()
        now = time.time()
        for b in r:
            k = toks.get(b.get('asset_id'))
            if not k: continue
            bids, asks = b.get('bids') or [], b.get('asks') or []
            bb = max(bids, key=lambda x: float(x['price'])) if bids else None
            ba = min(asks, key=lambda x: float(x['price'])) if asks else None
            self.write({'t': round(now, 3), 'rt': round(now - t0, 3), 'v': 'intl', 'g': f'{k[0]}@{k[1]}',
                        'b': float(bb['price']) if bb else None, 'bs': float(bb['size']) if bb else 0,
                        'a': float(ba['price']) if ba else None, 'as': float(ba['size']) if ba else 0,
                        'vt': int(b.get('timestamp') or 0)})
        self.stats['intl'] += 1

    def poll_kalshi(self, s):
        # NOTE: Kalshi's /markets list lags the real book by many seconds; /markets/orderbooks is the live one.
        t0 = time.time()
        tk = {g['kalshi']: k for k, g in self.games.items() if 'kalshi' in g}
        r = s.get(f'{KALSHI}/markets/orderbooks?' + '&'.join('tickers=' + t for t in tk), timeout=5)
        if r.status_code == 429:
            self.stats['k429'] = self.stats.get('k429', 0) + 1
            return 0.3
        now = time.time()
        for ob in r.json().get('orderbooks', []):
            k = tk.get(ob.get('ticker'))
            if not k: continue
            o = ob.get('orderbook_fp') or {}
            y, n = o.get('yes_dollars') or [], o.get('no_dollars') or []
            self.write({'t': round(now, 3), 'rt': round(now - t0, 3), 'v': 'kalshi', 'g': f'{k[0]}@{k[1]}',
                        'b': float(y[-1][0]) if y else None, 'bs': float(y[-1][1]) if y else 0,
                        'a': round(1 - float(n[-1][0]), 4) if n else None, 'as': float(n[-1][1]) if n else 0})
        self.stats['kalshi'] += 1

    def poll_score(self, s):
        j = s.get(f'https://site.api.espn.com/apis/site/v2/sports/{self.espn}/scoreboard', timeout=8).json()
        now = time.time()
        for e in j.get('events', []):
            c = e['competitions'][0]; st = c['status']
            sc = {x['homeAway']: (self.norm(x['team']['abbreviation']), int(x.get('score') or 0)) for x in c['competitors']}
            self.write({'t': round(now, 3), 'v': 'score', 'g': f"{sc['away'][0]}@{sc['home'][0]}", 'as': sc['away'][1], 'hs': sc['home'][1],
                        'p': st.get('period'), 'c': st.get('displayClock'), 'st': st['type']['state']})
        self.stats['score'] += 1

    def run(self, minutes, interval=1.0):
        th = []
        th.append(threading.Thread(target=self.loop, args=('us', self.poll_us, 10.0), daemon=True))
        th.append(threading.Thread(target=self.loop, args=('intl', self.poll_intl, interval), daemon=True))
        th.append(threading.Thread(target=self.loop, args=('kalshi', self.poll_kalshi, interval), daemon=True))
        th.append(threading.Thread(target=self.loop, args=('score', self.poll_score, 5.0), daemon=True))
        for t in th: t.start()
        end = time.time() + minutes * 60
        while time.time() < end:
            time.sleep(60)
            print(time.strftime('%H:%M:%S'), self.stats, flush=True)
        self.stop = True


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--league', default='nba'); ap.add_argument('--date', required=True)
    ap.add_argument('--minutes', type=float, default=240); ap.add_argument('--out', default='rec')
    ap.add_argument('--interval', type=float, default=1.0)
    a = ap.parse_args()
    R = Recorder(a.league, a.date, a.out)
    g = R.discover()
    print(len(g), 'games matched on 2+ exchanges:')
    for k, v in g.items(): print(' ', k, sorted(v))
    R.run(a.minutes, a.interval)
