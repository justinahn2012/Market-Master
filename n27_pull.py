"""N27 pull: big long-shot buys on resolved geopolitical Polymarket events, with wallet age at the time."""
import json, os, sys, time
import requests
D = 'https://data-api.polymarket.com/v2'; G = 'https://gamma-api.polymarket.com'
OUT = sys.argv[1]; os.makedirs(OUT, exist_ok=True)
s = requests.Session()
def get(url, **q):
    for i in range(8):
        try:
            r = s.get(url, params=q, timeout=30)
            if r.status_code == 429: time.sleep(float(r.headers.get('Retry-After', 3 * (i + 1)))); continue
            return r.json()
        except Exception: time.sleep(3)
    return {}
cut = time.time() - 365 * 86400
evf = f'{OUT}/events.json'
if not os.path.exists(evf):
    ev = {}
    for tag in ('geopolitics', 'world', 'middle-east', 'ukraine', 'china', 'iran', 'israel', 'venezuela'):
        off = 0
        while off < 3000:
            B = get(f'{G}/events', tag_slug=tag, closed='true', limit=100, offset=off, order='volume', ascending='false')
            if not B: break
            for e in B:
                end = e.get('endDate') or e.get('closedTime') or ''
                if float(e.get('volume') or 0) >= 250000 and end[:10] >= time.strftime('%Y-%m-%d', time.gmtime(cut)): ev[e['id']] = e
            off += 100
            if float(B[-1].get('volume') or 0) < 250000: break
    json.dump(ev, open(evf, 'w')); print('events', len(ev), flush=True)
ev = json.load(open(evf))
tf = f'{OUT}/trades.jsonl'; done = set()
if os.path.exists(tf): done = {json.loads(l)['event'] for l in open(tf)}
import threading
from concurrent.futures import ThreadPoolExecutor
lock = threading.Lock(); f = open(tf, 'a')
def one(item):
    eid, e = item
    res = {}
    for m in e.get('markets', []):
        try: res[m['conditionId']] = [float(x) for x in json.loads(m['outcomePrices'])]
        except Exception: pass
    cur = None; rows = []
    while True:
        q = dict(event_id=eid, filter_type='CASH', filter_amount=5000, taker_only='true', side='BUY', limit=500)
        if cur: q['cursor'] = cur
        j = get(f'{D}/trades', **q)
        for t in j.get('data', []):
            r = res.get(t['condition_id'])
            if not r or t['price'] > 0.40 or max(r) < 0.99: continue
            rows.append(dict(event=eid, title=e['title'], w=t['proxy_wallet'], ts=t['timestamp'], price=t['price'], usd=t['size'] * t['price'],
                             won=r[t['outcome_index']] > 0.5, market=t['condition_id']))
        cur = (j.get('pagination') or {}).get('next_cursor')
        if not cur: break
    with lock:
        for r_ in rows: f.write(json.dumps(r_) + '\n')
        f.write(json.dumps(dict(event=eid, marker=True)) + '\n'); f.flush()
        print(e['title'][:60], len(rows), flush=True)
with ThreadPoolExecutor(8) as ex:
    list(ex.map(one, [(k, v) for k, v in ev.items() if k not in done]))
f.close()
# wallet ages
wf = f'{OUT}/wallets.json'; W = json.load(open(wf)) if os.path.exists(wf) else {}
T = [json.loads(l) for l in open(tf)]; T = [t for t in T if not t.get('marker')]
def age(w):
    a = get(f'{D}/activity', user=w, limit=1, sort_by='TIMESTAMP', sort_direction='ASC').get('data', [])
    return w, (a[0]['timestamp'] if a else None)
todo = sorted({t['w'] for t in T} - set(W)); print('wallets to check', len(todo), flush=True)
with ThreadPoolExecutor(8) as ex:
    for i, (w, ts) in enumerate(ex.map(age, todo)):
        W[w] = ts
        if i % 500 == 0: json.dump(W, open(wf, 'w')); print('wallets', i, flush=True)
json.dump(W, open(wf, 'w'))
# prior trade counts for wallets that were new at trade time
pf = f'{OUT}/prior.json'; Pc = json.load(open(pf)) if os.path.exists(pf) else {}
for t in T:
    f0 = W.get(t['w'])
    if not f0 or t['ts'] - f0 > 7 * 86400: continue
    k = f"{t['w']}|{t['ts']}"
    if k in Pc: continue
    a = get(f'{D}/activity', user=t['w'], type='TRADE', end=t['ts'] - 1, limit=10).get('data', [])
    Pc[k] = len(a)
json.dump(Pc, open(pf, 'w')); print('done', len(T), 'trades', len(W), 'wallets')
