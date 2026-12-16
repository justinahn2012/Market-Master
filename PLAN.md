# Market-Master: execution plan

Written 2026-12-01 for the model that executes it. Work top to bottom. Each step has an ID, what to do, and a
"done when" test. Tick the box and add a one-line dated note under the step when it is finished.

## 0. How to work from this plan

1. Read `docs/FINDINGS.md` first. It says what is already tested and dead. Do not repeat it.
2. Do one phase per session. Start each session by running the phase's checks before writing code.
3. Keep changes small and pushed to `main`. The hourly `scan` workflow commits to `out/`, so `git pull --rebase` before every push.
4. Every new test goes in `docs/HYPOTHESES.md` **before** it is run (hypothesis, data, pass/fail rule), and its result goes there after. This is the multiple-testing ledger.
5. If a step needs something only Justin can do (section 8), do everything around it, then stop and ask once, plainly.
6. When a number looks too good, assume a data artifact and check the list in FINDINGS section 5 before reporting it.

## 1. Objective

Find and run strategies on **Polymarket US** that make money after fees, sized to their real capacity, with the evidence to
back each one. Kalshi and Polymarket (international) are price references only.

The working thesis after the research in FINDINGS: prices are efficient for anyone who **takes** quotes. The opportunity is
in **posting** orders on wide, thinly quoted ladders (alternate spreads and totals, halves, quarters, team totals), priced by a
score-distribution model. Everything in this plan either proves or kills that thesis cheaply, then scales it carefully.

Success test for the whole project: a live order-posting bot whose filled orders, measured against fair value at kickoff,
average at least +1¢ per share after fees and rebates over 500+ fills, with the lower end of a 90% interval above zero.

## 2. Hard rules

- **No real orders** until Phase 6, and only after Justin says "go live" in writing with a dollar cap. Until then every bot runs in paper mode.
- **Secrets never enter the repo.** This repo is public. API keys live in GitHub Actions secrets or a server environment only.
- Trade only on an exchange and in a state where Justin's account is permitted. Never work around a geographic block.
- Read-only public endpoints: stay inside their rate limits and their cache policy. Do not cache-bust Polymarket US.
- Stakes rules, once live: post-only orders, a per-game exposure cap, a daily loss stop, cancel everything 15 minutes before kickoff, and a kill switch that works from a phone.
- Statistical rules are in section 6. They are not optional.

## 3. What exists today

| Piece | File | State |
|---|---|---|
| Three-exchange recorder (about 1 Hz; Polymarket US at 30 s) | `recorder.py` | Works. Tested live on 4 NBA games. Moneylines only. |
| Recording analysis | `analyze.py` | Works. Gaps, durations, lead-lag, dashboard summary. |
| Full-game fair values and flags | `scan_nfl.py` | Works. 589 rungs, error about 0.8¢. |
| Half / quarter / team-total fair values | `derivs.py` | Works. 3,024 rungs. Second-half rule unverified. |
| Paper order-posting bot | `paper_maker.py` | Works. Full-game rungs only. 60 resting, 0 fills so far. |
| Wind and line-move signals | `signals.py` | Works. |
| Dashboard | `index.html` | Works locally. Needs GitHub Pages turned on. |
| Schedules | `.github/workflows/scan.yml`, `record.yml` | Pushed. **Never yet run on GitHub.** |

## 4. Phases

### Phase 0: make it run by itself (first session, about an hour)

- [x] **P0.1 Confirm the hourly scan runs on GitHub.** Check `gh api repos/justinahn2012/Market-Master/actions/runs`. Open the first `scan` run's log.
  Likely failures: an exchange refusing GitHub's addresses (look for 403/429), or a push race. Fix and re-run.
  *Done when:* three consecutive hourly runs commit fresh `out/*.json`.
- [ ] **P0.2 If an exchange blocks GitHub's servers,** move the pollers to a Cloudflare Worker on a cron trigger (Justin already deploys there) writing to the repo through the GitHub API, or to a $5 server. Decide by measuring, not guessing.
- [ ] **P0.3 Dashboard live.** Needs Justin: Settings → Pages → branch `main`, folder `/`. Then confirm `https://justinahn2012.github.io/Market-Master/` loads on a phone and shows the latest stamp.
- [ ] **P0.4 Thursday test.** After the Thursday-night `record` run: download the recording artifact, confirm all three exchanges logged and `out/live_summary.json` gained a row.
- [x] **P0.5 Tests.** Add `tests/` with pytest for: slug parsing and orientation for every market family (the most likely place for a sign error), the fee formula, `tilted` hitting its targets, and the paper bot's fill rule. Add a `ci.yml` that runs them on push.
  *Done when:* CI is green and a deliberately flipped sign makes it red.

### Phase 1: data foundation (this week, runs unattended after setup)

- [x] **P1.1 Record more than moneylines.** Add the main spread, main total and two neighbours each side to `recorder.py` for NFL, using Kalshi `/markets/orderbooks` and the Polymarket US multi-slug call.
- [x] **P1.2 Keep depth.** Store the top three price levels with sizes on each side, not just the best quote.
- [ ] **P1.3 Record every NFL window through the end of the season, and one NBA slate a night** (cheap, large sample). Store recordings as compressed release assets or workflow artifacts, never in git history.
- [ ] **P1.4 Volume timeline.** Hourly, log `sharesTraded` for a fixed panel of about 150 rungs per game (near the main line, all families). This answers the single most important open question: how much volume arrives before kickoff.
  *Done when:* one full Sunday is captured and a chart shows cumulative volume by hours-to-kickoff for each family.
- [x] **P1.5 Forecast log.** Save the wind, gust, direction, temperature and rain forecast for each outdoor game at 72h, 24h, 6h and 1h before kickoff, with the total at those times on each exchange.

### Phase 2: harden the pricing engine (2–3 sessions)

- [ ] **P2.1 One model.** Replace the full-game `Model` in `scan_nfl.py` with the `market_weights` approach from `derivs.py`, so full-game and derivative fair values come from the same weighted set of past games.
- [x] **P2.2 Walk-forward validation.** For seasons 2021–2025, price every half, quarter and team-total outcome using only earlier seasons and the closing spread and total. Report calibration by decile and Brier score against two baselines: league-average frequencies, and a normal approximation. Publish the table in `docs/MODEL.md`.
  *Done when:* calibration error is under 1.5¢ in every decile for first-half and team-total markets, or the families that fail are excluded from quoting.
- [x] **P2.3 Error bars per rung.** Bootstrap the weighted games to give each fair value a standard error. Quote margin = max(1.5¢, 2 × standard error). Replace the fixed margins in `paper_maker.py`.
- [x] **P2.4 Read the contract terms** for second-half, quarter, team-total and double-result markets (the `contractTermsUrl` field). Record how overtime, ties and postponements settle. Turn second-half markets on only once the rule is encoded and tested.
- [ ] **P2.5 Feature coverage checklist.** For the margin and total distributions, test each of these as an added conditioning variable, obvious first, and record in `docs/MODEL.md` what was and was not tested and what it was worth: roof and surface; wind speed, gust, crosswind component, rain, temperature; altitude; rest days and travel; division game; week of season; pace and pass rate of both teams; kicker range; both coaches' fourth-down and two-point tendencies; quarterback change; referee crew.
- [ ] **P2.6 More reference prices.** Add Kalshi's first-half and team-total series where they exist, so derivative ladders can be anchored to tight quotes.

### Phase 3: paper bot v2 (2 sessions, then let it run two full NFL weeks)

- [x] **P3.1 Quote the derivative families** that passed P2.2, alongside full-game rungs. Prioritise by measured pregame volume from P1.4.
- [ ] **P3.2 Better fill detection.** Poll resting rungs every 5 minutes on game day. Keep the strict rule (the market must have traded at or through our price).
- [ ] **P3.3 Measure what matters.** For every paper fill store fair value at fill, at +5, +30 and +60 minutes, at kickoff, and the settlement result. Report average edge at kickoff by family, hours-to-kickoff, book width, and how the fair value was built.
- [ ] **P3.4 Adverse-selection test.** Compare fair-value drift after our fills with drift at the same moments on rungs where we were not filled. If fills are followed by moves against us larger than the margin, the quotes are being picked off.
- [ ] **P3.5 Inventory.** Add per-game net exposure in points of spread and total, and skew quotes to flatten it. *(N2 result: hedging derivative fills with full-game markets removes only ~21% of risk. Use per-rung and per-game size caps and spread across games instead.)*
- [ ] **Gate A (decide to continue):** at least 300 paper fills; average edge at kickoff at least +1¢ after rebate; 90% interval above zero; no family with significantly negative edge still being quoted. If it fails, stop the bot work and move effort to section 5.

### Phase 4: signals (parallel, low effort)

- [x] **P4.1 Wind, done properly.** Pull historical forecasts for past games from the Open-Meteo historical forecast archive and re-run the unders test on the forecast available 24h before kickoff, not the game-time reading. Add crosswind (section 5, idea N6).
- [ ] **P4.2 Auto-log** every wind and momentum signal with the price on each exchange at signal time, then the closing price and result. Dashboard shows the running record.
- [ ] **P4.3 College football fade** (FINDINGS section 1): pre-register, then test on bowl season and on last season's games.
- [ ] **P4.4 Live model gap:** needs real-time Polymarket US data (Phase 5). Paper-log every instance of the price sitting 5¢+ below the model.

### Phase 5: account and real-time data (needs Justin; an hour of his time)

- [x] **P5.1** Justin completes Polymarket US identity verification in the iOS app, creates an API key, and adds it as GitHub secrets `PMUS_KEY_ID` and `PMUS_SECRET`. He confirms sports contracts are available to him.
- [x] **P5.2** Switch the recorder's Polymarket US leg to the authenticated websocket. Re-measure lead-lag against Kalshi with real-time data.
- [ ] **P5.3** Read the fee schedule and any maker-rebate or liquidity-reward programme from the API and the rulebook; store them in `docs/FEES.md` with the date. Confirm automated quoting is allowed for retail API users.
- [x] **P5.4** Read-only account check: balances, open orders, order history. No orders placed.

### Phase 6: live, small (only after Gate A and Justin's written go)

- [ ] **P6.1 Order manager** (`live/`): post-only limit orders, idempotent client order IDs, cancel-and-replace on fair-value moves, cancel-all before kickoff, reconcile fills against the exchange every cycle, and write an append-only ledger.
- [ ] **P6.2 Risk:** hard caps in code and in config: total exposure, per game, per rung, daily loss. A `KILL` file in the repo, or a workflow button, cancels everything and halts.
- [ ] **P6.3 Dry run for one slate** with orders priced far from the market, to prove the plumbing: placed, visible, cancelled, reconciled.
- [ ] **P6.4 Live at a $200 total cap** for two NFL weeks. Compare live fills with what the paper bot predicted for the same rungs.
- [ ] **Gate B (scale):** live edge at kickoff within a cent of paper, at least 200 live fills, no reconciliation errors. Then raise the cap in steps of 2×, re-checking each time.

### Phase 7: operations

- [x] **P7.1** Weekly report committed to `reports/` every Tuesday: fills, edge, profit and loss, signal record, model calibration drift.
- [x] **P7.2** Alerts to Justin's phone for: a quote that beats the fee by 3¢+, a wind signal at 6h before kickoff, a workflow failing twice in a row, any risk limit hit.
- [ ] **P7.3** Dashboard: add the volume timeline, paper and live profit curves, and model calibration.

## 5. Research queue

Run these beside the phases. One line in `docs/HYPOTHESES.md` before each. Stop any idea at its kill rule.

### Conventional (cheap, data in hand)

- **C1 Pregame share of volume** by family and hours-to-kickoff (P1.4). Kill the maker thesis for any family with under 5% of volume pregame.
- **C2 Polymarket US vs sportsbook close.** With a paid odds feed (about $30 a month) test whether Polymarket US lags sportsbook line moves by minutes. Kill if the lag is under 60 seconds at the median.
- **C3 Inactives.** In the 90 minutes before kickoff, do thin rungs reprice more slowly than the moneyline after the inactive list posts? Uses the recorder only.

### Outside the box

None of these appears in the research found so far. That is not proof nobody does them. Each is built on things already in this repo.

- **N1 Coherence arbitrage by linear programme.** The weighted set of past games in `derivs.market_weights` is a scenario book: every market's payoff is known in every scenario. Team totals must add up to the game total; halves must add up to the game; the margin is the difference of team totals. Different people quote each ladder. Solve a linear programme over all bids and asks on one game for the portfolio with the best worst-case payoff across scenarios.
  *Test:* run on every hourly snapshot. *Pass:* portfolios with a non-negative worst case after fees, or a worst case above −1¢ with expected value above +3¢. *Kill:* none in two weeks of snapshots.
- **N2 Scenario-hedged quoting.** When a posted order on a thin rung fills, hedge it at once with the deep moneyline, main spread and main total on the same exchange, using minimum-variance hedge ratios computed from the scenario book. The bot then earns the wide spread while carrying only the leftover mismatch, so it can quote far more size per dollar of risk.
  *Test:* in paper fills, compare the variance of hedged and unhedged profit. *Pass:* variance cut by half or more with edge still positive after the hedge's taker fees.
- **N3 Reserving methods for live games.** Treat points by quarter as a development triangle. Project the final total and margin with a Bornhuetter-Ferguson blend: the pregame line is the prior, points so far are the emergence, and the credibility given to each is fitted by quarter. Compare the fitted credibility with the weight the live market actually puts on the pregame line (the regression in FINDINGS). Use it to price live totals and team totals on thin ladders where no other exchange gives a reference.
  *Test:* walk-forward on `data/quarters.csv`, then against recorded live totals. *Kill:* if it does not beat the public win-probability model on held-out seasons.
- **N4 A volatility surface for a game.** Under a simple model the final margin is normal with a standard deviation that shrinks with time left. Back out the implied standard deviation from the moneyline, from each alternate spread and from each total, pregame and live. If one ladder implies a different volatility from another on the same game, one of them is wrong. Trade the cheap one against the dear one.
  *Test:* compute per snapshot; check whether gaps close. *Pass:* gaps above the fee that revert within the game.
- **N5 Parlay quoting.** Polymarket US markets carry `comboEnabled` and a request-for-quote configuration. Research on another exchange found multi-game parlays cost more than their legs multiplied. Being the seller of that markup is the profitable side. For same-game combinations, the scenario book gives the true joint probability, which a legs-multiplied price ignores.
  *First step:* find out whether a retail API account can answer quote requests. *Kill:* if it cannot.
- **N6 Crosswind, not wind speed.** Record each outdoor stadium's field direction. Split forecast wind into along-field and across-field parts. Kicks and deep passes should suffer most from crosswind and gusts. Test unders, field-goal misses and passing yards against each component for 1999–2026 using archived hourly weather at the stadium.
  *Pass:* crosswind adds predictive power beyond wind speed in a held-out era.
- **N7 Team-specific key numbers by credibility.** The league-wide chance of a 3- or 7-point margin hides coach effects: coaches who go for two and go for it on fourth down shift mass from 3 and 7 toward 1, 2, 5, 6 and 8. Blend each matchup's own history with the league prior using Bühlmann credibility and re-price alternate spreads at the key numbers.
  *Test:* does the blended estimate predict exact margins better out of sample? *Kill:* if the credibility factor fits below 0.05.
- **N8 The game is over before the price says so.** From play-by-play, flag the moment the leading team can run out the clock (ball, down, time, opponent timeouts). Check the minute prices already collected for 459 NFL games: how far below $1 was the leader at that moment, and for how long?
  *Pass:* 1¢ or more available for 60 seconds or more, net of the fee near $1 (which is small).
- **N9 An information clock for quotes.** Volatility in these markets arrives on a schedule: injury reports, inactives, weather updates, kickoff. Fit how much fair value moves in each window and widen or pull quotes ahead of the noisy ones, as option market-makers do around earnings.
  *Test:* in paper fills, does it cut adverse selection (P3.4) without cutting fills by more?

Order to run them: N1 and N8 first (data already in hand), then N6 and N7 (historical, cheap), then N3 and N4, then N2, N9 and N5, which need paper fills or account access.

## 6. Statistical standards

1. Weight by play or second and bootstrap **by game**; or take one fixed observation per game. Never average inside a game first.
2. A finding counts only if it holds in two separate periods, or in a pre-registered follow-up.
3. Report the number of things tested alongside any "significant" result. Expect one in twenty to pass by luck.
4. Mid prices are not executable prices. A taker result must be shown at the ask plus the fee. A maker result must be shown at kickoff fair value, not at fill.
5. Split every result by volume. Thin markets produce fake prices.
6. State what was not tested.

## 7. Gates at a glance

| Gate | Condition | If it fails |
|---|---|---|
| A (after Phase 3) | 300+ paper fills, +1¢ at kickoff after rebate, interval above zero | Stop bot work; pursue section 5 only |
| B (after P6.4) | Live matches paper within 1¢ over 200+ fills, clean reconciliation | Stay at the $200 cap and diagnose |

## 8. Only Justin can do these

- [ ] Turn on GitHub Pages (P0.3).
- [x] Polymarket US verification and API key, added as GitHub secrets (P5.1). Done 2026-12-02.
- [ ] Confirm which exchanges and contract types his account may trade.
- [ ] Decide on a paid odds feed for C2.
- [ ] The written "go live" and the dollar cap (Phase 6).

## Progress log

- 2026-12-01 P0.5: 20 tests in `tests/test_core.py` (fees, re-weighting, fill rule, slug orientation for full-game and derivative markets, history consistency). Flipping the spread sign in either parser turns CI red. `ci.yml` runs them on every push.
- 2026-12-01 P0.1: first `scan` run on GitHub succeeded in 4.5 minutes (all steps, results committed). No exchange blocks GitHub's servers, so P0.2 is not needed.
- 2026-12-01 Polymarket US quote calls (`/bbo`) allow about 5 calls then a ~10 s lockout. `pmus.py` paces them at one per 2.1 s. The paper bot is capped at 40 resting orders to stay inside the hourly budget.
- 2026-12-01 P1.4 started: `volume_panel.py` samples 15 fixed rungs per game each hour into `out/volume/`.
- 2026-12-01 N8 killed (see HYPOTHESES). N1 first snapshot: no incoherence; `coherence.py` now runs hourly to collect two weeks.
- 2026-12-01 P1.1/P1.2: recorder now tracks, for NFL, the moneyline plus the 5 spread and 5 total rungs nearest 50c on all three exchanges (349 instruments on a 12-game Sunday), with top-3 depth. Shared keys (`ml`, `sp:<side>:<k>`, `tot:<k>`) are oriented the same on every exchange. Kalshi kept up at 1 call/s with no rate-limit errors. `analyze_rungs.py` added; record workflow runs it.
- 2026-12-01 First rung snapshot (Sunday games, pregame): near the main line Polymarket US is tight (spreads 0.5c, totals 1.5c median) and within 0.3c of the other exchanges. Room to rest an order 1.5c from fair: 4% of spread snapshots, 15% of total snapshots. The wide books are further from the main line.
- Bug found: Polymarket US multi-slug calls return 20 markets by default; `limit=100` needed. The 2026-12-01 college basketball probe saw only about half its games because of this.
- Bug found: ESPN scoreboard defaults to the previous week; recorder now passes the date.
- 2026-12-01 P1.5: `signals.py` appends every outdoor game's hourly forecast (wind, gust, direction, temp, rain) with the market's main total to `out/forecast_log.csv`. P1.3: nightly NBA recording added (23:20 UTC).
- 2026-12-01 P2.2 done (see docs/MODEL.md, HYPOTHESES P2.2). The history-weighted model was noisier than a normal approximation. Derivative fair value is now the average of the two; quoting is limited to families that passed (1h spread, 1h total, 1h and full-game team points, 2q and 4q totals). Quarter-1 spread/total and quarter-3 total are display only.
- 2026-12-01 P2.3 done in a simpler form than planned: per-rung uncertainty = half the gap between the two models + 1c (median 2.6c); 1.5c where a tight quote sits on the same ladder. Flags need edge after fee above it; resting orders sit at least twice it from fair. After this change, 6 flags remained, all Dolphins team-total overs in the most lopsided game, where the models are weakest. Treat as paper candidates, not edges.
- 2026-12-01 P2.4: each Polymarket US market's description states the rule. Second-half spreads/totals and full-game team totals include overtime; quarter markets exclude it. `History` already matched. Second-half total (validated) is now quotable; second-half spreads and team totals stay unvalidated.
- 2026-12-01 P3.1: paper bot reads this run's `nfl_scan.json` and `derivs.json` (no second scan), splits 50 slots between full-game and validated derivative rungs, rests orders max(3c, 2 x uncertainty) from fair, and keeps each order's hourly fair-value history (start of P3.3). Polymarket US has no public trade history, so fills are judged from the last trade price each hour; this undercounts fills.
- 2026-12-01 P7.2: `alerts.py` + workflow step. Alerts post as comments on a GitHub issue labelled `alerts` (the GitHub app pushes them to a phone if the repo is watched). Fires on: a full-game or validated derivative quote 3c+ past fair after the fee; wind 15+ mph within 24h of kickoff; any failed step. Deduplicated for 21 days.
- 2026-12-01 P3.2 (partial): scans every 20 minutes on Sunday mornings 13:00-18:00 UTC.
- 2026-12-01 N7 killed (coach key-number credibility is zero). P4.1 under way: hourly ERA5 weather at kickoff for ~4,500 outdoor games being fetched.
- 2026-12-01 N3 killed (market beats the reserving projection at every quarter end). Pregame total deserves ~97-99% credibility for remaining points.
- 2026-12-01 P4.1a: windy unders weaker on independent ERA5 wind (55-56% at 15+ mph). New lead N10, rain: 58% / 67% unders at 2mm+ by era. Rain amounts added to the forecast log, dashboard and alerts; forward test on forecasts pre-registered.
- 2026-12-01 N4 (volatility surface) folded into N1 for pregame: the coherence LP already checks every cross-ladder inconsistency with exact payoffs. A live version needs real-time data (Phase 5).
- 2026-12-01 P7.1: `weekly_report.py` + `report.yml` (Tuesdays 15:10 UTC): paper fills and edge by market type, volume by family and share before kickoff, research ledger, needs-Justin list. Posted to the alerts issue.
- 2026-12-01 P7.3 (partial): dashboard gains volume-near-the-main-line and cross-ladder consistency tables.
- 2026-12-01 First volume sample: derivative rungs nearest 50c (1h spread/total/team totals, 1q total, full-game team totals) show 0 shares traded (median) five days out; full-game spreads 417, totals 37, moneylines ~20,000. C1 will say whether they trade closer to kickoff.
- Day-ahead weather forecasts carry no edge (N10). P2.5 feature checklist: weather (wind, gusts, rain, direction not yet with field orientation) tested; rest days, travel, pace, coaching tendencies (key numbers: N7 killed), referees, altitude, surface, QB change **not tested**. The market's own lines already absorb most of these, so they are low priority until a fill-level edge exists.
- 2026-12-02 Pipeline fixes found by running it on GitHub: (1) two runs finishing back to back conflicted on `out/` files; saves now rebase with `-X theirs`. (2) The alert step failed when a just-created issue was not yet searchable; it now takes the number from the create call, stores it in `out/alerts_issue`, and can no longer block saving. (3) Weather requests timed out from GitHub at 20 s; now 45 s with retries. First full clean run with alerts: 03:36 UTC. Issue #1 is the alerts thread.
- 2026-12-02 The hourly cron (`7 * * * *`) has not fired yet; runs so far were triggered by pushes. Check the Actions tab for `schedule` events at the next session. If none by 2026-12-02 12:00 UTC, push an empty change to `.github/workflows/scan.yml` (GitHub sometimes needs one after a repo's first workflows).
- 2026-12-02 GitHub's cron never fired (0 scheduled runs in 9 hours; all 23 scans were push-triggered). Added `ticker.yml` + `tick.py`: a job that dispatches scan/record/report at their UTC times and restarts itself every ~5h45m. Cron lines kept (scan moved to :09) in case GitHub's scheduler starts working. Check `ticker` is running at the start of every session.
- 2026-12-02 N2, N6 killed; N5 blocked until Phase 5 (combo RFQ quoting needs an API key, a private websocket and a ~200 ms response from an always-on server; retail maker eligibility unconfirmed). Research queue status: N1 running (two weeks of hourly checks), N2/N3/N6/N7/N8 killed, N4 folded into N1, N5 blocked, N9 needs paper fills, N10 forward test running.

- 2026-12-02 P5.1 and P5.4 done: Justin's key is in repo secrets and works (account reads return 200; nothing about the account is printed because logs are public). The websocket gives full books and every trade with the aggressor side. `pmus_ws.py` now records it alongside every game recording (first live use: KC@LA Thursday). P5.2 lead-lag re-measure follows that game. Next: switch paper-bot fill detection to real trade prints (replaces the slow `sharesTraded` polling).
- 2026-12-02 N11 (ESPN win probability) and N12 (trailing team, on real in-game Kalshi prices, 459 games) killed: in-game prices are fair and more accurate than ESPN. Kalshi history back to Aug 2025 is now a reusable in-game dataset for future ideas.
- 2026-12-04 P5.2 done on KC@LA: US now first on live moves, no tradable lag. Recorder fixed (10-subscription limit dropped totals; one connection per 500 markets). Paper bot: 8 fills, +$14.73 marked to fair. New idea queue item: player props (largest unmodelled family by trade count). Removed delayed GitHub crons from record/report.
- 2026-12-04 Player props (Justin: "we should definitely do player props"). N13 on Kalshi, 2026 season (134 games, 31,942 rungs): no edge taking prices; overs overpriced 1–5 points from 40¢ up, smaller than the spread. Polymarket US prop books are 8–18¢ wide (Kalshi 2–4¢) and agree with Kalshi where both are tight, so props joined the paper bot as a third group: fair = Kalshi mid shaded for the over bias (`props.py`, hourly), 20 of 60 paper slots. Inventory cap (P3.5) added: one position per rung and side. Running: 2025-season replication (`n13` job) and the maker test on real fills (N13d, `n13d` job).
- 2026-12-04 N13 2025 replication: over bias same direction, not significant; shade pooled. N13d maker test: sellers of overs +1.1¢/contract, interval spans zero. Props stay in the paper bot (first prop paper fill: sold DJ Moore 50+ receiving yards at 53.5¢ vs fair 52.4¢).
- 2026-12-07 First settled paper results: +$183 real vs −$22 at closing fair (luck); hourly quotes get picked off on full-game/derivative rungs, so P3.3 adverse selection is the open problem: next step is a websocket-driven paper quoter that re-quotes within seconds and counts fills from real trade prints. Props held edge to kickoff. P5.2 confirmed on 10 games. N10: 2 of 3 unders.

## Idea queue added 2026-12-15 (Justin: "more research … line movements or even parlays or something")
Ordered by expected value of testing. Each needs a HYPOTHESES entry before it runs.
- **N15 Parlay seller (tested 12-16: inconclusive, outcome noise too large over 16 days).** Kalshi parlay buyers reportedly lose ~15¢ per $; makers quote through RFQ. Test the seller's side on real Kalshi combo trades. If it holds, the follow-up is a paper RFQ quoter on Polymarket US combos (retail maker eligibility to confirm) using our leg fair values and a correlation model (we have per-game joint distributions from `market_weights`).
- **N18 Correlated legs.** Same-game combos where the legs move together (favorite + over, QB yards + WR yards, team win + RB rushing yards). Compare combo prices with our joint model and outcomes on Kalshi combo trades, by correlation type. Either side may be mispriced; makers price correlation coarsely.
- **N14 Line movement (killed 12-15).** Momentum T−72h→T−24h, late steam, overreaction fade, on Kalshi hourly history.
- **N19 News latency.** Inactives (90 min before kickoff) and in-game injuries: how fast do Polymarket US props and moneylines reprice after the official news? Use ESPN news/injury feeds and the websocket recorder; a taker edge exists only if repricing takes more than a few seconds.
- **N20 Sportsbook leads.** Do sharp sportsbook lines (Pinnacle via a paid odds feed) move before prediction markets pregame? Needs an odds API key from Justin (The Odds API has a free tier).
- **N21 Game-total over bias.** Props showed over-buying; 64% of totals money goes to overs (published study). Test Kalshi game totals and team totals the way N13 tested props, and the maker side with real fills.
- **N22 Other sports with the same maker approach.** NBA and college basketball props and quarters on Polymarket US, with Kalshi as the reference price; NBA has nightly volume, so paper fills accumulate 5x faster than NFL.
- **N23 Closing-line value as the headline metric.** Report every paper fill's value at the close (already `marked_at_close`); a strategy is only real if this is positive over hundreds of fills, regardless of short-run results.
- **N24 Rule mismatches.** Differences between Kalshi and Polymarket US settlement rules (inactive players, overtime in quarter markets, stat corrections) that make the same-named market worth different amounts.
- Dead on arrival (already tested): schedule spots and classic angles (FINDINGS), referee crews (N16), last-minutes longshots (N17), ESPN win probability (N11), trailing team (N12).
- 2026-12-16 N14 killed; N15 inconclusive. Next in the queue: N18 (combo price vs product of leg prices at trade time: a pricing test that needs few days) and confirming whether a retail Polymarket US account can quote combos.
