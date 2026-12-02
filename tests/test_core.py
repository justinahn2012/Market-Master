import os, sys, json
import numpy as np, pandas as pd, pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scan_nfl, derivs, paper_maker


# ---------- fees ----------
def test_fee_shape():
    o = pd.DataFrame(dict(fair=[.5], bid=[.40], ask=[.45], fee=[.11], tick=[.01]))
    c = scan_nfl.classify(o, 0.015)
    assert c.take_buy.iloc[0] == pytest.approx(.5 - .45 - .11 * .45 * .55)
    assert c.take_sell.iloc[0] == pytest.approx(.40 - .5 - .11 * .40 * .60)


# ---------- tilted re-weighting hits its targets ----------
def test_tilted_hits_targets():
    rng = np.random.default_rng(0)
    x = rng.normal(0, 6, 5000); y = rng.normal(45, 5, 5000)
    w = scan_nfl.tilted(np.ones_like(x), [x, y], [-14.0, 38.0])
    assert (w * x).sum() == pytest.approx(-14.0, abs=1e-3)
    assert (w * y).sum() == pytest.approx(38.0, abs=1e-3)
    assert w.min() >= 0 and w.sum() == pytest.approx(1.0)


# ---------- paper fill rule ----------
@pytest.mark.parametrize('action,price,last,traded,expect', [
    ('bid', .40, .40, 10, True), ('bid', .40, .39, 10, True), ('bid', .40, .41, 10, False),
    ('ask', .60, .60, 10, True), ('ask', .60, .61, 10, True), ('ask', .60, .59, 10, False),
    ('bid', .40, .30, 0, False),                     # no trade since posting
])
def test_fill_rule(action, price, last, traded, expect):
    od = dict(action=action, price=price, traded_at_post=0)
    assert paper_maker.is_filled(od, dict(traded=traded, last=last)) is expect
    assert paper_maker.is_filled(od, None) is False


# ---------- Polymarket US slug orientation (full game) ----------
class FakeResp:
    def __init__(self, js): self.js = js; self.status_code = 200
    def json(self): return self.js

class FakeSession:
    def __init__(self, markets): self.markets = markets; self.calls = 0
    def get(self, url, **kw):
        self.calls += 1
        return FakeResp({'markets': self.markets if self.calls == 1 else []})

def mk(slug, line=None, bid=.40, ask=.42):
    return dict(slug=slug, line=line, gameStartTime='2026-12-06T18:00:00Z', feeCoefficient=.11, orderPriceMinTickSize=.01,
                bestBidQuote={'value': str(bid)}, bestAskQuote={'value': str(ask)})

def test_us_orientation():
    U, meta = scan_nfl.pull_us(FakeSession([
        mk('aec-nfl-dal-sea-2026-12-07', bid=.27, ask=.28),
        mk('asc-nfl-dal-sea-2026-12-07-neg-7pt5', -7.5, .10, .12),
        mk('asc-nfl-dal-sea-2026-12-07-pos-7pt5', 7.5, .55, .56),
        mk('tsc-nfl-dal-sea-2026-12-07-total-44pt5', 44.5, .69, .73),
    ]))
    r = lambda **q: U[np.logical_and.reduce([U[k] == v for k, v in q.items()])].iloc[0]
    a = r(kind='win', side='away'); assert (a.bid, a.ask) == (.27, .28)
    h = r(kind='win', side='home'); assert h.bid == pytest.approx(.72) and h.ask == pytest.approx(.73)
    # neg-7pt5: away -7.5 -> away covers 8+
    x = r(kind='spread', side='away', k=8); assert (x.bid, x.ask) == (.10, .12)
    # pos-7pt5: away +7.5 -> its short side is home -7.5 -> home covers 8+
    y = r(kind='spread', side='home', k=8); assert y.bid == pytest.approx(.44) and y.ask == pytest.approx(.45)
    t = r(kind='total', side='over', k=45); assert (t.bid, t.ask) == (.69, .73)
    assert meta['dal@sea']['date'] == '2026-12-07'


def test_axis_consistency():
    R = lambda **k: type('R', (), k)
    assert scan_nfl._axis(R(kind='spread', side='home', k=4)) == ('M', 4, False)
    # away covers 4 (away margin >= 4) == NOT(home margin >= -3)
    assert scan_nfl._axis(R(kind='spread', side='away', k=4)) == ('M', -3, True)
    assert scan_nfl._axis(R(kind='total', side='over', k=45)) == ('T', 45, False)


# ---------- derivative slug parsing ----------
@pytest.mark.parametrize('slug,expect', [
    ('asc-nfl-dal-sea-2026-12-07-1h-neg-3pt5', dict(period='1h', what='margin_gt', x=3.5)),
    ('asc-nfl-dal-sea-2026-12-07-1h-pos-3pt5', dict(period='1h', what='margin_gt', x=-3.5)),
    ('tsc-nfl-dal-sea-2026-12-07-1q-9pt5', dict(period='1q', what='total_gt', x=9.5)),
    ('tsc-nfl-dal-sea-2026-12-07-tt-dal-20pt5', dict(period='fg', what='away_gt', x=20.5)),
    ('tsc-nfl-dal-sea-2026-12-07-tt1h-sea-10pt5', dict(period='1h', what='home_gt', x=10.5)),
    ('atc-nfl-dal-sea-2026-12-07-winner-2q-draw', dict(period='2q', what='draw')),
    ('atc-nfl-dal-sea-2026-12-07-winner-1h-sea', dict(period='1h', what='home_win')),
])
def test_deriv_parse(slug, expect):
    p = derivs.parse(slug)
    assert p['game'] == 'dal@sea'
    for k, v in expect.items(): assert p[k] == v

def test_deriv_parse_rejects_full_game():
    assert derivs.parse('asc-nfl-dal-sea-2026-12-07-neg-3pt5') is None
    assert derivs.parse('tsc-nfl-dal-sea-2026-12-07-total-44pt5') is None


# ---------- history sanity: halves add up, home/away mirrored ----------
def test_history_consistency():
    H = derivs.History()
    assert np.allclose(H.us['1h'] + H.us['2h'], H.us['fg'])
    assert np.allclose(H.us['1q'] + H.us['2q'], H.us['1h'])
    n = H.n
    assert np.allclose(H.us['fg'][:n], H.them['fg'][n:])      # mirrored copy
    assert np.allclose(H.s[:n], -H.s[n:])


def test_pmus_auth_is_read_only(monkeypatch):
    import base64, pytest, pmus_auth
    monkeypatch.setenv('PMUS_KEY_ID', 'k'); monkeypatch.setenv('PMUS_SECRET', base64.b64encode(b'\x01' * 32).decode())
    h = pmus_auth.headers('GET', '/v1/account/balances')
    assert set(h) == {'X-PM-Access-Key', 'X-PM-Timestamp', 'X-PM-Signature'}
    for m, p in (('POST', '/v1/orders'), ('GET', '/v1/order/preview'), ('DELETE', '/v1/orders/open')):
        with pytest.raises(PermissionError):
            pmus_auth.headers(m, p)
