"""Polymarket US public quote calls, paced for its rate limit (about 5 calls, then a ~10 s lockout; Retry-After honoured)."""
import time, requests

PUS = 'https://gateway.polymarket.us/v1'
_last = [0.0]
SPACING = 2.1          # seconds between calls; measured sustainable rate is about one call every 2 s


def bbo(s, slug, tries=4):
    for a in range(tries):
        wait = _last[0] + SPACING - time.time()
        if wait > 0: time.sleep(wait)
        _last[0] = time.time()
        r = s.get(f'{PUS}/markets/{slug}/bbo', timeout=10)
        if r.status_code == 200:
            d = r.json().get('marketData') or {}
            f = lambda k: float(d[k]['value']) if isinstance(d.get(k), dict) and d[k].get('value') not in (None, '') else None
            return dict(traded=float(d.get('sharesTraded') or 0), oi=float(d.get('openInterest') or 0), last=f('lastTradePx'),
                        bid=f('bestBid'), ask=f('bestAsk'))
        if r.status_code == 404: return None
        time.sleep(float(r.headers.get('Retry-After') or 5) + 0.5)
    return None
