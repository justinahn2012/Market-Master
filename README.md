# Market-Master

**Start here:** [`PLAN.md`](PLAN.md) is the step-by-step plan. [`docs/FINDINGS.md`](docs/FINDINGS.md) is what has been tested so far.

Watches NFL prediction markets for the handful of situations that held up in testing, and paper-trades them.
Read-only public data. **Nothing in this repo places a real order.**

## What runs

| File | What it does | When |
|---|---|---|
| `scan_nfl.py` | Builds a fair value for every Polymarket US moneyline / spread / total rung from the tight quotes on Kalshi and Polymarket (international), with a key-number model filling the gaps. Flags quotes that beat the taker fee and books wide enough to post into. | hourly |
| `derivs.py` | Prices first-half, quarter and team-total rungs with a score-distribution model whose weights are tuned to reproduce each game's full-game prices. | hourly |
| `signals.py` | Wind forecast at kickoff for outdoor games; line-move momentum (72h → 24h). | hourly |
| `paper_maker.py` | Pretend order-posting bot. A paper order only counts as filled if the real market later traded at or through its price. Tracks edge at fill and at kickoff. | hourly |
| `recorder.py` | Logs top-of-book on all three exchanges about once a second during games, plus live scores. | game windows |
| `analyze.py` | Turns a recording into gap / duration / lead-lag numbers. | after each recording |
| `index.html` | Phone-friendly dashboard that reads `out/*.json`. | — |

## Things learned the hard way (keep these in mind when changing code)

- Kalshi's `/markets` list **lags the real book by many seconds**. Use `/markets/orderbooks`.
- Polymarket US public endpoints are **cached for 30 seconds**. Real-time needs an account API key (not set up yet).
- Polymarket (international) is closed to US traders. It is used here only as a price reference.
- Averaging "edge" within each game before averaging across games is biased. Weight by play/second and bootstrap by game.

## Turning it on

1. Repo → Settings → Pages → deploy from branch `main`, folder `/ (root)`. The dashboard is then at the Pages address.
2. Repo → Actions → enable workflows. `scan` runs hourly; `record` runs in NFL game windows. Both can be run by hand from the Actions tab.
3. Public repos get free Actions minutes. In a private repo the recorder alone uses roughly 75 hours a month, which is over the free allowance.
