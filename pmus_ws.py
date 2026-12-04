"""Real-time Polymarket US recorder (authenticated websocket, read-only).

Subscribes to every market for one league and date (moneylines, spreads, totals,
halves, quarters, team totals) and writes compact lines to rec/pmusws_<league>_<date>.jsonl:
  {"t": recv_unix, "k": "b", "s": slug, "b": [[px, qty] x3], "a": [[px, qty] x3], "v": sharesTraded, "st": state}
  {"t": recv_unix, "k": "t", "s": slug, "p": price, "q": qty, "ts": tradeTime, "ag": taker side, "id": id}
Reconnects when the server closes the socket (it does so on deploys).
"""
import argparse, asyncio, json, os, time
import requests
import pmus_auth as A

GW = 'https://gateway.polymarket.us/v1'


def slugs_for(league, date):
    s = requests.Session(); out = []; off = 0
    while off < 80000:
        ms = s.get(f'{GW}/markets?limit=500&offset={off}&closed=false&active=true', timeout=40).json().get('markets', [])
        if not ms: break
        off += len(ms)
        out += [m['slug'] for m in ms if m['slug'].split('-')[1:2] == [league] and date in m['slug']]
    return sorted(set(out))


def top(levels, n=3):
    return [[float(x['px']['value']), float(x['qty'])] for x in (levels or [])[:n]]


PER_CONN = 500        # the server allows 10 subscriptions per connection: 5 x 100 slugs, book + trades
MAX_SLUGS = 6000      # keep core markets first; player props (astatc-) last


PROPS = False         # player-stat markets (astatc-): ~10x the messages; off unless --props
LAST = {}             # slug -> last written top of book, to skip unchanged updates


def order(slugs):
    if not PROPS: slugs = [s for s in slugs if not s.startswith('astatc-')]
    rank = lambda s: (s.startswith('astatc-'), s)
    return sorted(slugs, key=rank)[:MAX_SLUGS]


async def run(slugs, fn, until):
    slugs = order(slugs)
    groups = [slugs[i:i + PER_CONN] for i in range(0, len(slugs), PER_CONN)]
    f = open(fn, 'a')
    ns = await asyncio.gather(*(conn(g, f, until, k) for k, g in enumerate(groups)))
    f.close()
    return sum(ns)


async def conn(slugs, f, until, cid):
    import websockets
    path = '/v1/ws/markets'; n = 0
    if True:
        await asyncio.sleep(cid * 0.5)
        while time.time() < until:
            try:
                async with websockets.connect(A.WS + path, additional_headers=A.headers('GET', path), max_size=2**24) as ws:
                    for i in range(0, len(slugs), 100):
                        chunk = slugs[i:i + 100]
                        await ws.send(json.dumps({'subscribe': {'requestId': f'md{i}', 'subscriptionType': 'SUBSCRIPTION_TYPE_MARKET_DATA', 'marketSlugs': chunk}}))
                        await ws.send(json.dumps({'subscribe': {'requestId': f'tr{i}', 'subscriptionType': 'SUBSCRIPTION_TYPE_TRADE', 'marketSlugs': chunk}}))
                    while time.time() < until:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=30)
                        except asyncio.TimeoutError:
                            continue
                        t = round(time.time(), 3); d = json.loads(raw)
                        if 'marketData' in d:
                            m = d['marketData']
                            rec = dict(t=t, k='b', s=m['marketSlug'], b=top(m.get('bids')), a=top(m.get('offers')),
                                       v=(m.get('stats') or {}).get('sharesTraded'), st=m.get('state'))
                            key = (str(rec['b']), str(rec['a']), rec['st'])
                            if LAST.get(rec['s']) == key: continue
                            LAST[rec['s']] = key
                        elif 'trade' in d:
                            m = d['trade']
                            rec = dict(t=t, k='t', s=m['marketSlug'], p=float(m['price']['value']), q=float(m['quantity']['value']),
                                       ts=m.get('tradeTime'), ag=(m.get('taker') or {}).get('side'), id=m.get('id'))
                        else:
                            rec = dict(t=t, k='x', c=cid, m=str(d)[:300])
                        f.write(json.dumps(rec, separators=(',', ':')) + '\n'); n += 1
                        if n % 500 == 0: f.flush()
            except Exception as e:
                f.write(json.dumps(dict(t=time.time(), k='reconnect', c=cid, e=f'{type(e).__name__}: {str(e)[:150]}')) + '\n'); f.flush()
                await asyncio.sleep(3)
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--league', default='nfl'); ap.add_argument('--date', required=True)
    ap.add_argument('--minutes', type=float, default=240); ap.add_argument('--out', default='rec')
    ap.add_argument('--props', action='store_true')
    a = ap.parse_args()
    global PROPS; PROPS = a.props
    if not A.have_keys():
        print('no PMUS keys; skipping real-time leg'); return
    os.makedirs(a.out, exist_ok=True)
    slugs = slugs_for(a.league, a.date)
    print(len(slugs), 'markets')
    if not slugs: return
    fn = f'{a.out}/pmusws_{a.league}_{a.date}.jsonl'
    n = asyncio.run(run(slugs, fn, time.time() + a.minutes * 60))
    print(n, 'messages ->', fn)


if __name__ == '__main__':
    main()
