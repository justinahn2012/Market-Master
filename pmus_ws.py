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


async def run(slugs, fn, until):
    import websockets
    path = '/v1/ws/markets'; n = 0
    with open(fn, 'a') as f:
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
                        elif 'trade' in d:
                            m = d['trade']
                            rec = dict(t=t, k='t', s=m['marketSlug'], p=float(m['price']['value']), q=float(m['quantity']['value']),
                                       ts=m.get('tradeTime'), ag=(m.get('taker') or {}).get('side'), id=m.get('id'))
                        else:
                            rec = dict(t=t, k='x', m=str(d)[:300])
                        f.write(json.dumps(rec, separators=(',', ':')) + '\n'); n += 1
                        if n % 500 == 0: f.flush()
            except Exception as e:
                f.write(json.dumps(dict(t=time.time(), k='reconnect', e=f'{type(e).__name__}: {str(e)[:150]}')) + '\n'); f.flush()
                await asyncio.sleep(3)
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--league', default='nfl'); ap.add_argument('--date', required=True)
    ap.add_argument('--minutes', type=float, default=240); ap.add_argument('--out', default='rec')
    a = ap.parse_args()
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
