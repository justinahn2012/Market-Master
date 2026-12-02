"""Phase 5 checks (P5.1 key works, P5.4 read-only account check, P5.2 real-time feed).

The repo and its Actions logs are public, so this prints and saves only HTTP status
codes, field names and public market data. No balances, positions or order details.
Writes out/phase5/check.json and out/phase5/ws_<UTC>.jsonl (public market messages).
"""
import asyncio, json, os, sys, time
from datetime import datetime, timezone
import requests
import pmus_auth as A

OUT = 'out/phase5'
SECS = int(os.environ.get('WS_SECONDS', '300'))


def account_check(s):
    res = {}
    for p in ('/v1/account/balances', '/v1/orders/open', '/v1/portfolio/positions'):
        try:
            r = A.get(s, p)
            body = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
            res[p] = dict(status=r.status_code,
                          fields=sorted(body.keys()) if isinstance(body, dict) else type(body).__name__,
                          error=(body.get('message') or body.get('code')) if r.status_code >= 400 and isinstance(body, dict) else None)
        except Exception as e:
            res[p] = dict(status=None, error=type(e).__name__)
        print(p, res[p])
    return res


def pick_slugs(s):
    from scan_nfl import pull_us
    P, meta = pull_us(s)
    if P.empty: return []
    ml = list(P[P.kind == 'win'].slug.unique())
    P = P.assign(d=(P.bid.fillna(.5) - .5).abs()).sort_values('d')
    rungs = [x for x in P[(P.kind != 'win') & P.bid.notna()].slug.unique()][:20]
    return (ml + rungs)[:40]


async def ws_capture(slugs, s, stamp):
    import websockets
    path = '/v1/ws/markets'
    url = A.WS + path
    n = 0; kinds = {}; first = None
    gw = []
    fn = f'{OUT}/ws_{stamp}.jsonl'
    async with websockets.connect(url, additional_headers=A.headers('GET', path), max_size=2**23) as ws:
        for i, t in enumerate(('SUBSCRIPTION_TYPE_MARKET_DATA', 'SUBSCRIPTION_TYPE_TRADE')):
            await ws.send(json.dumps({'subscribe': {'requestId': f'r{i}', 'subscriptionType': t, 'marketSlugs': slugs}}))
        end = time.time() + SECS; nextgw = 0
        with open(fn, 'w') as f:
            while time.time() < end:
                if time.time() >= nextgw:   # gateway snapshot for comparison (public, 30 s cache)
                    nextgw = time.time() + 15
                    try:
                        q = '&'.join(f'slug={x}' for x in slugs)
                        r = s.get(f'https://gateway.polymarket.us/v1/markets?limit=100&{q}', timeout=20)
                        for m in r.json().get('markets', []):
                            f.write(json.dumps({'src': 'gateway', 't': time.time(), 'age': r.headers.get('Age'),
                                                'slug': m['slug'], 'bid': (m.get('bestBidQuote') or {}).get('value'),
                                                'ask': (m.get('bestAskQuote') or {}).get('value')}) + '\n')
                    except Exception as e:
                        print('gateway', type(e).__name__)
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=5)
                except asyncio.TimeoutError:
                    continue
                n += 1; first = first or time.time()
                try:
                    d = json.loads(msg)
                    k = ','.join(sorted(d.keys())) if isinstance(d, dict) else type(d).__name__
                except Exception:
                    d, k = msg[:500], 'text'
                kinds[k] = kinds.get(k, 0) + 1
                f.write(json.dumps({'src': 'ws', 't': time.time(), 'msg': d}) + '\n')
    return dict(messages=n, seconds=SECS, kinds=kinds, file=fn)


def main():
    os.makedirs(OUT, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%MZ')
    res = dict(utc=stamp, keys_present=A.have_keys())
    if not res['keys_present']:
        print('PMUS_KEY_ID / PMUS_SECRET not set'); json.dump(res, open(f'{OUT}/check.json', 'w'), indent=1); return 1
    s = requests.Session()
    res['account'] = account_check(s)
    slugs = pick_slugs(s); res['slugs'] = slugs
    print(len(slugs), 'slugs')
    try:
        res['ws'] = asyncio.run(ws_capture(slugs, s, stamp))
    except Exception as e:
        res['ws'] = dict(error=f'{type(e).__name__}: {str(e)[:200]}')
    print('ws', res['ws'])
    json.dump(res, open(f'{OUT}/check.json', 'w'), indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
