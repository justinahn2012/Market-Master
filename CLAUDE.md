# Working in this repo

1. Read `PLAN.md` (what to do, in order) and `docs/FINDINGS.md` (what is already known and what is dead) before anything else.
2. No real orders. Everything is paper mode until `PLAN.md` Phase 6 and Justin's written go-ahead with a dollar cap.
3. This repo is public. Never commit keys, tokens, account details or personal information.
4. The hourly `scan` workflow commits to `out/`. Run `git pull --rebase` before every push. Push to `main`.
5. Log every new test in `docs/HYPOTHESES.md` before running it, and its result after.
6. Follow the statistical standards in `PLAN.md` section 6. When a number looks too good, check `docs/FINDINGS.md` section 5 first.
7. Justin reads on a phone. Report in plain words: what changed, what the numbers were, what is needed from him.

Quick checks: `python scan_nfl.py`, `python derivs.py`, `python signals.py`, `python paper_maker.py` each run in under two minutes and print a summary.

Local runs write to `out/`, which the hourly job also commits. Before committing, run `git checkout -- out/ && git clean -fdq out/` so only the job's results are saved. The jobs rebase with `-X theirs`, so their results win any conflict in `out/`.

Scheduling: GitHub's cron did not fire for this repo, so `ticker.yml` (driven by `tick.py`) starts all scheduled jobs. If you add or change a schedule, change it in `tick.py` too. At the start of a session, confirm a `ticker` run is in progress.
