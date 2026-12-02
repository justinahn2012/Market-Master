#!/usr/bin/env python3
"""Three-exchange top-of-book recorder.

Polls Polymarket US, Polymarket (international) and Kalshi about once a second for the
same set of games and appends one compact JSON line per quote to a .jsonl file.
Also logs live scores from ESPN so price moves can be tied to game events.

usage: python3 recorder.py --league nba --date 2026-12-01 --minutes 240 --out rec/
Only public, read-only market data is used. No account, no orders.
"""
import argparse, json, math, os, re, threading, time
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
        """Find the same games, and for NFL the 5 spread and 5 total rungs nearest 50c, on all three exchanges.
        Every instrument gets a shared key: 'ml' (away team wins), 'sp:<side>:<k>' (<side> wins by k or more), 'tot:<k>' (total >= k).
        Recorded prices are always for that key's YES, flipped where an exchange lists the other side."""
        s = requests.Session()
        y, mo, d = self.date.split('-')
        games, extra = {}, {}
        # ---- Polymarket US: aec- moneyline (quote = away team); NFL asc-/tsc- full-game rungs
        off = 0
        pat = re.compile(rf'(aec|asc|tsc)-{self.usl}-([a-z0-9]+)-([a-z0-9]+)-{self.date}(-(neg|pos|total)-(\d+)pt5)?$')
        while off < 80000:
            ms = s.get(f'{PUS}/markets?limit=500&offset={off}&closed=false&active=true', timeout=30).json().get('markets', [])
            if not ms: break
            for m in ms:
                g = pat.match(m['slug'])
                if not g: continue
                a, h = self.norm(g.group(2)), self.norm(g.group(3))
                if g.group(1) == 'aec':
                    games.setdefault((a, h), {})['ml'] = {'us': (m['slug'], False)}
                elif self.league == 'nfl' and g.group(4):
                    L = int(g.group(6)) + 1
                    key = 'tot:%d' % L if g.group(5) == 'total' else ('sp:away:%d' % L if g.group(5) == 'neg' else 'sp:home:%d' % L)
                    try: mid = (float(m['bestBidQuote']['value']) + float(m['bestAskQuote']['value'])) / 2
                    except Exception: continue
                    if g.group(5) == 'pos': mid = 1 - mid
                    extra.setdefault((a, h), {})[key] = (m['slug'], g.group(5) == 'pos', mid)
            off += len(ms)
        for gk, ex in extra.items():
            if gk not in games: continue
            for pre in ('sp:', 'tot:'):
                keep = sorted([k for k in ex if k.startswith(pre)], key=lambda k: abs(ex[k][2] - 0.5))[:5]
                for k in keep: games[gk][k] = {'us': ex[k][:2]}
        # ---- Polymarket international: token0 of the moneyline = away team; spreads/totals by line
        ev = s.get(f'{GAMMA}/events?series_id={self.pser}&closed=false&limit=200', timeout=30).json()
        import datetime as _dt
        nxt = (_dt.date.fromisoformat(self.date) + _dt.timedelta(days=1)).isoformat()   # night games are sometimes filed under the UTC date
        for e in ev:
            g = re.fullmatch(rf'{self.league}-([a-z0-9]+)-([a-z0-9]+)-({self.date}|{nxt})', e['slug'])
            if not g: continue
            ml = [m for m in e['markets'] if m.get('sportsMarketType') == 'moneyline']
            if not ml: continue
            a, h = self.norm(g.group(1)), self.norm(g.group(2))
            if (a, h) not in games: continue
            G = games[(a, h)]
            G['ml']['intl'] = (json.loads(ml[0]['clobTokenIds'])[0], False)
            an = json.loads(ml[0]['outcomes'])[0]
            for m in e['markets']:
                t = m.get('sportsMarketType')
                if t == 'spreads':
                    k = int(math.ceil(abs(float(m['line'])))); side = 'away' if json.loads(m['outcomes'])[0] == an else 'home'
                    key = f'sp:{side}:{k}'
                elif t == 'totals': key = 'tot:%d' % math.ceil(float(m['line']))
                else: continue
                if key in G: G[key]['intl'] = (json.loads(m['clobTokenIds'])[0], False)
        # ---- Kalshi: <series>-<yy><MON><dd><AWAY><HOME>-<suffix>
        tag = f'{y[2:]}{[k for k, v in MON.items() if v == int(mo)][0]}{d}'
        def pair(teams):
            for (a, h) in games:
                cands = {x.upper() for x in (a, h)} | {k.upper() for k, v in self.alias.items() if v in (a, h)}
                ca = {a.upper()} | {k.upper() for k, v in self.alias.items() if v == a}
                ch = {h.upper()} | {k.upper() for k, v in self.alias.items() if v == h}
                if any(teams == x + z for x in ca for z in ch): return (a, h)
        series = [(self.kser, 'ml')] + ([('KXNFLSPREAD', 'sp'), ('KXNFLTOTAL', 'tot')] if self.league == 'nfl' else [])
        for ser, kind in series:
            ms = []
            for _ in range(8):
                r = s.get(f'{KALSHI}/markets?series_ticker={ser}&status=open&limit=1000', timeout=30)
                if r.status_code == 200: ms = r.json().get('markets', []); break
                time.sleep(3)
            for m in ms:
                p = m['ticker'].split('-')
                if not p[1].startswith(tag): continue
                gk = pair(p[1][len(tag):])
                if not gk: continue
                if kind == 'ml':
                    if self.norm(p[2]) == gk[0]: games[gk]['ml']['kalshi'] = (m['ticker'], False)
                    continue
                k = int(math.ceil(float(m['floor_strike'])))
                if kind == 'tot': key = f'tot:{k}'
                else:
                    team = self.norm(re.sub(r'\d+$', '', p[2]))
                    key = f"sp:{'away' if team == gk[0] else 'home'}:{k}"
                if key in games[gk]: games[gk][key]['kalshi'] = (m['ticker'], False)
            time.sleep(1.5)
        self.games = {k: v for k, v in games.items() if len(v.get('ml', {})) >= 2}
        self.inst = [dict(g=f'{a}@{h}', k=key, venue=ven, id=ref[0], flip=ref[1])
                     for (a, h), G in self.games.items() for key, vs in G.items() for ven, ref in vs.items()]
        self.write({'t': time.time(), 'v': 'meta', 'games': {f'{a}@{h}': {k: {vv: r[0] for vv, r in v.items()} for k, v in G.items()} for (a, h), G in self.games.items()}})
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

    def emit(self, i, now, rt, bids, asks, **extra):
        """bids/asks: lists of (price, size) best first, for the instrument as listed. Flip if the key is the other side."""
        if i['flip']:
            bids, asks = [(round(1 - p, 4), q) for p, q in asks], [(round(1 - p, 4), q) for p, q in bids]
        rec = {'t': round(now, 3), 'rt': round(rt, 3), 'v': i['venue'], 'g': i['g'], 'k': i['k'],
               'b': bids[0][0] if bids else None, 'bs': bids[0][1] if bids else 0, 'a': asks[0][0] if asks else None, 'as': asks[0][1] if asks else 0}
        if len(bids) > 1 or len(asks) > 1: rec['d'] = [bids[:3], asks[:3]]
        rec.update(extra)
        self.write(rec)

    def poll_us(self, s):
        # Polymarket US public data is served through a 30-second cache; 'age' is how old the snapshot was when received.
        I = {i['id']: i for i in self.inst if i['venue'] == 'us'}; ids = list(I)
        for j in range(0, len(ids), 40):
            t0 = time.time()
            r = s.get(f'{PUS}/markets?limit=100&' + '&'.join('slug=' + x for x in ids[j:j + 40]), timeout=8)   # default page size is 20
            if r.status_code != 200: return 2
            age = int(r.headers.get('Age', 0)); now = time.time()
            for m in r.json().get('markets', []):
                i = I.get(m['slug'])
                if not i: continue
                q = lambda x: float(m[x]['value']) if m.get(x) and m[x].get('value') not in (None, '') else None
                b, a = q('bestBidQuote'), q('bestAskQuote')
                self.emit(i, now, now - t0, [(b, None)] if b is not None else [], [(a, None)] if a is not None else [], age=age)
        self.stats['us'] += 1

    def poll_intl(self, s):
        I = {i['id']: i for i in self.inst if i['venue'] == 'intl'}; ids = list(I)
        for j in range(0, len(ids), 100):
            t0 = time.time()
            r = s.post(f'{CLOB}/books', json=[{'token_id': t} for t in ids[j:j + 100]], timeout=5).json()
            now = time.time()
            for b in r:
                i = I.get(b.get('asset_id'))
                if not i: continue
                bids = sorted(((float(x['price']), float(x['size'])) for x in b.get('bids') or []), reverse=True)
                asks = sorted((float(x['price']), float(x['size'])) for x in b.get('asks') or [])
                self.emit(i, now, now - t0, bids, asks, vt=int(b.get('timestamp') or 0))
        self.stats['intl'] += 1

    def poll_kalshi(self, s):
        # NOTE: Kalshi's /markets list lags the real book by many seconds; /markets/orderbooks is the live one.
        I = {i['id']: i for i in self.inst if i['venue'] == 'kalshi'}; ids = list(I)
        for j in range(0, len(ids), 40):
            t0 = time.time()
            r = s.get(f'{KALSHI}/markets/orderbooks?' + '&'.join('tickers=' + t for t in ids[j:j + 40]), timeout=5)
            if r.status_code == 429:
                self.stats['k429'] = self.stats.get('k429', 0) + 1
                return 0.3
            now = time.time()
            for ob in r.json().get('orderbooks', []):
                i = I.get(ob.get('ticker'))
                if not i: continue
                o = ob.get('orderbook_fp') or {}
                y = [(float(p), float(q)) for p, q in (o.get('yes_dollars') or [])][::-1]          # best (highest) YES bid first
                n = [(round(1 - float(p), 4), float(q)) for p, q in (o.get('no_dollars') or [])][::-1]  # NO bids -> YES asks, best first
                self.emit(i, now, now - t0, y, n)
        self.stats['kalshi'] += 1

    def poll_score(self, s):
        j = s.get(f'https://site.api.espn.com/apis/site/v2/sports/{self.espn}/scoreboard?dates={self.date.replace("-", "")}', timeout=8).json()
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
    for k, v in g.items(): print(' ', k, {key: sorted(vs) for key, vs in v.items()})
    R.run(a.minutes, a.interval)
