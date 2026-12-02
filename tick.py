#!/usr/bin/env python3
"""Minute-by-minute dispatcher used by .github/workflows/ticker.yml (all times UTC).

Each entry: (weekday or None, hour or None, minute, workflow, inputs). weekday: Mon=0 ... Sun=6.
Keep in step with the cron lines in the workflows themselves.
"""
import argparse, datetime as dt, subprocess, time

JOBS = [
    (None, None, 7, 'scan.yml', {}),                      # hourly scan
    (6, 13, 27, 'scan.yml', {}), (6, 13, 47, 'scan.yml', {}),   # Sunday mornings, every 20 min
    (6, 14, 27, 'scan.yml', {}), (6, 14, 47, 'scan.yml', {}),
    (6, 15, 27, 'scan.yml', {}), (6, 15, 47, 'scan.yml', {}),
    (6, 16, 27, 'scan.yml', {}), (6, 16, 47, 'scan.yml', {}),
    (6, 17, 27, 'scan.yml', {}), (6, 17, 47, 'scan.yml', {}),
    (4, 0, 50, 'record.yml', {'league': 'nfl', 'minutes': '300'}),    # Thursday night game (Fri 00:50 UTC)
    (6, 17, 40, 'record.yml', {'league': 'nfl', 'minutes': '330'}),   # Sunday early window
    (6, 20, 45, 'record.yml', {'league': 'nfl', 'minutes': '300'}),   # Sunday late window
    (0, 0, 55, 'record.yml', {'league': 'nfl', 'minutes': '300'}),    # Sunday night game (Mon 00:55 UTC)
    (1, 0, 50, 'record.yml', {'league': 'nfl', 'minutes': '300'}),    # Monday night game (Tue 00:50 UTC)
    (None, 23, 20, 'record.yml', {'league': 'nba', 'minutes': '300'}),  # NBA nightly slate
    (1, 15, 10, 'report.yml', {}),                                    # weekly report, Tuesday
]


def due(now):
    for wd, hr, mi, wf, inp in JOBS:
        if now.minute == mi and (hr is None or now.hour == hr) and (wd is None or now.weekday() == wd):
            yield wf, inp


def dispatch(wf, inp):
    cmd = ['gh', 'workflow', 'run', wf, '--ref', 'main'] + sum((['-f', f'{k}={v}'] for k, v in inp.items()), [])
    r = subprocess.run(cmd, capture_output=True, text=True)
    print(time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), wf, inp, 'ok' if r.returncode == 0 else f'FAILED: {r.stderr.strip()[:200]}', flush=True)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--minutes', type=float, default=345); ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    end = time.time() + a.minutes * 60; last = None
    while time.time() < end:
        now = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
        if now != last:
            for wf, inp in due(now):
                (print('would run', now, wf, inp) if a.dry else dispatch(wf, inp))
            last = now
        time.sleep(20)


if __name__ == '__main__':
    main()
