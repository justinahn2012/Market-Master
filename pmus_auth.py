"""Signed, read-only access to the Polymarket US account API (api.polymarket.us).

Keys come from the environment only (PMUS_KEY_ID, PMUS_SECRET), set as GitHub
Actions secrets. This module refuses anything except GET on an allowlist of
read-only paths, so no code path here can place or cancel an order.
Signing follows the official polymarket-us SDK: Ed25519 over
timestamp_ms + METHOD + path (path without query string), base64 in X-PM-* headers.
"""
import base64, os, time

API = 'https://api.polymarket.us'
WS = 'wss://api.polymarket.us'
READ_ONLY = ('/v1/account/balances', '/v1/orders/open', '/v1/portfolio/positions',
             '/v1/portfolio/activities', '/v1/ws/markets')


def have_keys():
    return bool(os.environ.get('PMUS_KEY_ID') and os.environ.get('PMUS_SECRET'))


def headers(method, path):
    from nacl.signing import SigningKey
    if method != 'GET' or path.split('?')[0] not in READ_ONLY:
        raise PermissionError(f'read-only module: {method} {path} not allowed')
    ts = str(int(time.time() * 1000))
    raw = base64.b64decode(os.environ['PMUS_SECRET'].strip())
    key = SigningKey(raw[:32])
    sig = key.sign(f'{ts}{method}{path.split("?")[0]}'.encode()).signature
    return {'X-PM-Access-Key': os.environ['PMUS_KEY_ID'].strip(), 'X-PM-Timestamp': ts,
            'X-PM-Signature': base64.b64encode(sig).decode()}


def get(session, path, **kw):
    return session.get(API + path, headers=headers('GET', path), timeout=30, **kw)
