#!/usr/bin/env python3
"""P7.2 alerts. Reads this run's outputs and prints a short markdown message if anything is worth a look; remembers what it
already sent (out/alerts_sent.json) so nothing repeats.  The workflow posts the message as a GitHub issue comment, which the
GitHub app delivers to a phone for anyone watching the repo.

Alerts: a quote beating fair value by 3c+ after the fee (validated markets only); wind 15+ mph within 24h of kickoff;
any failed step in this run (passed in as FAILED="step1 step2").
"""
import json, os, time
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = lambda f: os.path.join(HERE, 'out', f)


def load(f):
    try: return json.load(open(OUT(f)))
    except Exception: return None


def main():
    sent = load('alerts_sent.json') or {}
    now = time.time(); lines = []
    sc = load('nfl_scan.json')
    if sc:
        o = pd.DataFrame(sc['rows'])
        for r in o[o.take_edge > 0.03].itertuples():
            key = f'take:{r.slug}:{round(r.take_edge, 2)}'
            if key in sent: continue
            sent[key] = now
            lines.append(f'- **Quote beats fair** {r.game.upper()} {r.kind} {r.side} {int(r.k)}: bid {r.bid:.3f} / ask {r.ask:.3f}, fair {r.fair:.3f} ({r.fair_src}), edge after fee {r.take_edge*100:.1f}c')
    dv = load('derivs.json')
    if dv:
        d = pd.DataFrame(dv['rows'])
        if 'flag' in d:
            for r in d[d.flag & (d.take_edge > 0.03)].itertuples():
                key = f'dtake:{r.slug}:{round(r.take_edge, 2)}'
                if key in sent: continue
                sent[key] = now
                lines.append(f'- **Derivative quote beats fair** {r.game.upper()} {r.label}: bid {r.bid:.3f} / ask {r.ask:.3f}, fair {r.fair:.3f} (uncertainty {r.unc*100:.1f}c), edge after fee {r.take_edge*100:.1f}c')
    sg = load('signals.json')
    if sg:
        for w in sg.get('wind', []):
            if not w.get('outdoor') or w.get('wind') is None: continue
            rain = w.get('rain_mm') or 0
            if w['wind'] < 15 and rain < 2: continue
            hrs = (pd.Timestamp(w['kick']).timestamp() - now) / 3600
            if not 0 < hrs <= 24: continue
            key = f"wind:{w['game']}:{w['kick'][:10]}"
            if key in sent: continue
            sent[key] = now
            lines.append(f"- **Weather** {w['game'].upper()} kicks off in {hrs:.0f}h: wind {w['wind']:.0f} mph, gusts {w['gust']:.0f}, rain {rain:.1f} mm. Backtest: unders ~55% at 15+ mph wind, ~58-67% at 2mm+ rain (rain is unproven on forecasts). Market total now {w.get('book_total')}.")
    failed = os.environ.get('FAILED', '').split()
    if failed:
        lines.append(f"- **Workflow step failed:** {', '.join(failed)}. See the Actions tab.")
    sent = {k: v for k, v in sent.items() if now - v < 21 * 86400}
    json.dump(sent, open(OUT('alerts_sent.json'), 'w'))
    if lines:
        msg = f"**{time.strftime('%a %b %d %H:%M UTC', time.gmtime())}**\n" + '\n'.join(lines)
        open(OUT('alert_message.md'), 'w').write(msg)
        print(msg)
    elif os.path.exists(OUT('alert_message.md')):
        os.remove(OUT('alert_message.md'))


if __name__ == '__main__':
    main()
