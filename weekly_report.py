#!/usr/bin/env python3
"""P7.1 weekly report -> reports/<ISO week>.md. Plain words, phone-sized. Reads out/ only."""
import glob, json, os, time
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = lambda f: os.path.join(HERE, 'out', f)
load = lambda f: json.load(open(OUT(f))) if os.path.exists(OUT(f)) else None


def paper_section():
    st = load('paper.json')
    if not st: return ['No paper-bot data yet.']
    O = pd.DataFrame(st['orders'])
    if 'group' not in O: O['group'] = 'full game'
    O['group'] = O.group.fillna('full game')
    L = [f"Orders posted so far: {len(O)} ({int((O.status == 'open').sum())} resting, {int((O.status == 'cancelled').sum())} cancelled, {int((O.status == 'filled').sum())} filled)."]
    F = O[O.status == 'filled'].copy()
    if len(F):
        sg = np.where(F.action == 'bid', 1, -1)
        F['edge_fill'] = sg * (F.fair_at_fill - F.price); F['edge_close'] = sg * (F.fair_last - F.price)
        reb = 0.0125 * F.price * (1 - F.price)
        L.append(f"Filled: {len(F)} orders, {F.fill_size.sum():.0f} shares. Average edge at fill {F.edge_fill.mean()*100:+.2f}c, at kickoff {F.edge_close.mean()*100:+.2f}c (plus rebate {reb.mean()*100:.2f}c).")
        for g, d in F.groupby('group'):
            se = d.edge_close.std() / np.sqrt(len(d)) if len(d) > 1 else np.nan
            L.append(f"- {g}: {len(d)} fills, edge at kickoff {d.edge_close.mean()*100:+.2f}c (standard error {se*100:.2f}c)")
        gate = len(F) >= 300 and F.edge_close.mean() + reb.mean() >= 0.01
        L.append(f"Gate A (300+ fills, +1c at kickoff): {'**met**' if gate else 'not yet'}.")
    else:
        L.append('No paper fills yet. Fills are judged hourly from the last trade, so this undercounts.')
    return L


def volume_section():
    fs = sorted(glob.glob(OUT('volume/*.csv')))
    if not fs: return ['No volume data yet.']
    V = pd.concat(pd.read_csv(f) for f in fs)
    if V.empty: return ['No volume data yet.']
    last = V.sort_values('t').groupby('slug').tail(1)
    first = V.sort_values('t').groupby('slug').head(1).set_index('slug').traded
    last = last.assign(added=last.traded.values - first.reindex(last.slug).values)
    t = last.groupby('family').agg(rungs=('slug', 'size'), traded_median=('traded', 'median'), added_median=('added', 'median'))
    L = ['Shares traded per rung (fixed panel near the main line), median across rungs:', '', '| market | rungs | total traded | added this week |', '|---|---|---|---|']
    for fam, r in t.iterrows(): L.append(f'| {fam} | {int(r.rungs)} | {r.traded_median:,.0f} | {r.added_median:,.0f} |')
    # share of volume before kickoff for finished games
    done = V.groupby('game').hours_to_kick.min()
    fin = done[done < -3].index
    if len(fin):
        W = V[V.game.isin(fin)].sort_values('t')
        pre = W[W.hours_to_kick > 0].groupby('slug').traded.max(); post = W.groupby('slug').traded.max()
        sh = (pre / post).replace([np.inf], np.nan).dropna()
        fam = W.drop_duplicates('slug').set_index('slug').family
        s = sh.groupby(fam.reindex(sh.index)).median()
        L += ['', 'Share of each rung\'s volume traded **before kickoff** (finished games, median):'] + [f'- {k}: {v*100:.0f}%' for k, v in s.items()]
    return L


def research_section():
    p = os.path.join(HERE, 'docs', 'HYPOTHESES.md')
    rows = [l for l in open(p) if l.startswith('| ') and not l.startswith('| ID') and not l.startswith('|---')]
    L = []
    for r in rows:
        c = [x.strip() for x in r.strip().strip('|').split('|')]
        if len(c) >= 6:
            res = c[5].replace('**', '').split('. ')[0][:160] if c[5] else 'running'
            L.append(f'- {c[0]}: {res}')
    co = load('coherence.json')
    if co:
        best = max(co['games'], key=lambda g: g.get('ev_at_floor', 0))
        L.append(f"- Coherence check latest ({co['stamp']}): best worst-case {max(g['worst_case'] for g in co['games'])*100:+.2f}c; best EV at a -1c floor {best.get('ev_at_floor', 0)*100:+.2f}c ({best['game']}).")
    return L


def main():
    wk = time.strftime('%G-W%V', time.gmtime())
    md = [f'# Market-Master weekly report, {wk}', '', f"Generated {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}.", '',
          '## Paper bot', ''] + paper_section() + ['', '## Volume', ''] + volume_section() + ['', '## Research ledger', ''] + research_section() + \
         ['', '## Needs Justin', '', '- GitHub Pages for the dashboard (Settings, Pages, branch main, folder /), if not done.',
          '- Polymarket US identity check and API key (Phase 5), when ready.']
    os.makedirs(os.path.join(HERE, 'reports'), exist_ok=True)
    open(os.path.join(HERE, 'reports', f'{wk}.md'), 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
