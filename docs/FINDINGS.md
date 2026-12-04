# Findings so far (as of 2026-12-01)

Read this before testing anything. It lists what has already been tested, with sample sizes, so work is not repeated.
"Edge" is in cents per $1 contract. Break-even at sportsbook −110 odds is 52.4%.

## 1. Things that looked like an edge and still stand (weakly)

| Lead | Evidence | Caveat |
|---|---|---|
| Unders in windy outdoor NFL games | Game-file wind 15+ mph: 57.2% (1999–2014), 56.4% (2015–2026), 674 games. Re-tested with independent ERA5 wind at the stadium: 54.8% / 55.9% (n 135/136); 10+ mph 55.3% / 60.1% (n 655/579). | Weaker on independent data. Still the actual weather, not the forecast. |
| Unders in rain (new, 2026-12-01) | ERA5 rain 2mm+ around kickoff: 58.4% (1999–2014, n 178), 66.7% (2015–2026, n 171); rises steadily with rain amount; with 10+ mph wind 69% (n 145). Market lowers total ~1 point. | Found while testing wind, not pre-registered; weaker 2009–17 (57%). On forecasts issued a day ahead (2024–26, 488 games) there is no edge: forecast rain 2mm+ went 43% under (n 28); forecast wind 15+ mph 48% (n 25). The market prices the forecast; any edge needs late information. |
| Line-move momentum (Polymarket moneyline) | Move between 72h and 24h before kickoff predicts the last-24h move: beta 0.20, t 3.0, n 462. Moves of 2¢+ continued +0.93¢ (n 82, t 3.3). | Smaller than a taker fee. Useful only for choosing which side to post on. |
| Live price vs public win-probability model (NFL) | Polymarket 5–10¢ below the nflfastR model, after removing the kickoff gap: +6.3¢ pooled (t 2.6). 2025: +8.2¢ (t 2.7). 2026: +2.6¢ (t 0.6). | Unproven. Prices were mid-market, not executable. Needs live paper log. |
| College football: fade a 15¢+ move about 60 minutes in | +4.4¢ (t 2.2, n 468); +7.9¢ in the top-volume fifth (n 101). | One season. Found among many tests. |
| NHL pregame favourites slightly overpriced | Priced 58.0%, won 55.4% (n 1,312, t −1.9). | About 1¢ after fee. Not actionable alone. |

## 2. Tested and dead (do not re-test without new data)

- **Trailing teams are underpriced (NFL live).** 459 games (2025 + 2026), minute prices joined to play-by-play. No deficit × quarter × favourite/underdog cell was mispriced in both seasons.
- **Live prices miscalibrated by level.** Every price band within about 2¢ (NFL). NBA (1,751 games) and NHL (1,312 games): slope of outcome on live price is 1.00 ± 0.06 at every stage; the pregame price adds nothing once the live price is known. The "overreact early, underreact late" result from the academic literature does not appear on Polymarket.
- **Fade the last play.** Nothing consistent. A fourth-quarter version (+3.6¢) failed: no dose-response, and one bet per game gave −0.9¢.
- **Key numbers mispriced on alternate spread ladders.** 178 games, about 11,000 rungs at kickoff: calibrated. Implied mass on a 3-point favourite win 8.4% vs 8.7% historical; 7 points 6.2% vs 5.5%; 10 points 3.9% vs 3.0%.
- **Classic sportsbook angles** (home underdogs, primetime home teams, off a bye, fade streaks, after a blowout, divisional or late-season or playoff underdogs): 49–54%, none profitable in both eras. Big home underdogs (+7.5 or more) faded from 59.5% to 55% (180 recent games).
- **Longshot moneylines.** Underdogs of +400 or longer lost 13–16% per bet.
- **Cross-exchange arbitrage, pregame.** Polymarket US vs Kalshi, 547 matching contracts: average gap 0.4¢, 9 crossed, 0 profitable after fees.
- **Cross-exchange arbitrage, live.** NBA, 1 Hz, 9,528 game-seconds over 4 games: crossed by 1¢+ in 1.62% of seconds, 2¢+ in 0.04%; profitable after both fees in 0.021% (two one-second windows, about 100 shares). On 55 moves of 3¢+, Kalshi moved first 36%, Polymarket 16%, same second 47%.
- **Polymarket US lagging the others (lead-lag taker).** 248 live NBA snapshots: never beyond both other exchanges by more than its fee. College basketball, 654 live snapshots over 14 games: 0.2%.
- **Taker mispricings on first-half, quarter and team-total markets.** 3,024 rungs priced with the distribution model: 3 beat the model by 2¢+ after the fee, all in one lopsided game where the model has the least history.
- **College basketball "huge edges" in price history.** An artifact. In thin games the recorded price collapses toward 50¢ when the order book empties at tip-off. The effect is zero in the top fifth of games by volume.

## 2b. Model validation (2026-12-01)

- History-weighted (similar-games) distributions are too noisy for half, quarter and team-total markets; a normal curve with a mean linear in spread and total scores better out of sample. Neither matches live tight quotes better than about 2c; their average does about 1.7c. Model uncertainty is therefore about the size of any taker "edge" on these markets. See docs/MODEL.md.
- First-quarter markets and the third-quarter total are badly fit by both (lumpy scoring). Not quoted.

## 3. Where the room is

- Polymarket US moneylines are tight (about 1¢, often 0.25¢) and deep.
- Wide books: 385 of 589 full-game spread/total rungs, and about 2,400 of 3,024 half/quarter/team-total rungs, leave room to rest an order 1.5–3¢ from fair value.
- Volume: five days before kickoff those rungs barely trade (median 0 shares on wide rungs). By the end of two finished primetime games, the median spread rung had traded 92k–135k shares and the median total rung 67k–159k; moneylines about 21M. How much of that is pregame is unknown. Measuring it is the paper bot's job.
- Fair-value accuracy: full-game rungs, leave-one-out error 0.8¢ on average (90th percentile 1.8¢). The derivative model reproduces held-out full-game prices to about 0.5¢ and the nine tight derivative quotes to 1.6¢.

## 4. Facts about the exchanges (verified by hand; re-verify before relying on them)

- **Polymarket (international)**, `gamma-api.polymarket.com` and `clob.polymarket.com`: closed to US traders. Used as a price reference only. Sports taker fee 0.05·p·(1−p), makers free. `prices-history` gives mid prices at 1-minute fidelity, not executable prices. Night games are sometimes filed under the UTC date.
- **Polymarket US**, public data at `gateway.polymarket.us/v1`: **every public endpoint is cached for 30 seconds** (`Cache-Control: public, max-age=30`; the `Age` header says how old the snapshot is). `/markets/{slug}/bbo` and `/book` are rate limited at roughly a few requests per second; `/markets?slug=a&slug=b…` returns many quotes in one call. Real-time data and trading need an account API key (`api.polymarket.us`). Each market carries `feeCoefficient` (0.11 seen on 2026-12-01) and `orderPriceMinTickSize`. Published fee schedules changed several times in 2026; read the live field.
- **Polymarket US, authenticated** (`api.polymarket.us`, checked 2026-12-02 with Justin's key): requests are signed with Ed25519 over `timestamp_ms + METHOD + path` (no query string), sent as `X-PM-Access-Key`, `X-PM-Timestamp`, `X-PM-Signature`. The websocket `/v1/ws/markets` (subscribe `SUBSCRIPTION_TYPE_MARKET_DATA` / `SUBSCRIPTION_TYPE_TRADE` with `marketSlugs`) sends the **full order book** in quarter-cent ticks with `stats.sharesTraded`, and **every trade** with price, size and the taker's side. This is the public trade history the gateway lacks. Midweek, the gateway missed 12 of 13 top-of-book changes. The server drops sockets on deploys: reconnect. One NFL game has ~750 markets (all halves, quarters and team totals). `pmus_auth.py` refuses anything but GETs on read-only paths.
- **Kalshi**, `api.elections.kalshi.com/trade-api/v2`: `/markets` list quotes **lag the real book by many seconds**; use `/markets/orderbooks?tickers=a&tickers=b` (best YES bid is the last entry of `yes_dollars`; YES ask is 1 − last `no_dollars` price). Taker fee 0.07·p·(1−p); NFL series also charge makers 0.0175·p·(1−p). Unauthenticated rate limit is a shared token bucket: expect 429s and back off. Sports contracts are not offered in every US state.
- **Slug conventions (Polymarket US):** `aec-` moneyline (quote is the away team), `asc-…-neg-7pt5` = away −7.5, `asc-…-pos-7pt5` = away +7.5, `tsc-…-total-44pt5` = over 44.5, `tsc-…-tt-dal-20pt5` team total, period tags `1h 2h 1q 2q 3q 4q`, `atc-…-winner-1q-draw` three-way.
- Overtime (from market descriptions, 2026-12-01): second-half markets and full-game team totals include it; quarter markets exclude it.

- **In-game prices vs ESPN and the trailing team (N11, N12; 2026-12-02).** Kalshi minute bid/ask candles for 459 regular and postseason games (Aug 2025 to Nov 2026, live and `/historical` endpoints) against ESPN's per-play win probability. Kalshi is more accurate than ESPN (Brier 0.157 vs 0.162, difference significant). Trading ESPN's disagreements loses or breaks even after fees. Buying a trailing or leading team the first time its price enters a band wins at almost exactly the price; every band loses the spread plus fee (1.4–2.6¢). The "trailing team is underpriced" idea is dead on real market prices too. Data: `n11_pull.py` (about 15 minutes for all games), `n11_an.py`, `n12_an.py`.
- **Historical intraday data available:** Kalshi keeps every trade and 1-minute bid/ask candles back to Aug 2025 (older than the cutoff in `GET /historical/cutoff` moves to `/historical/...`, with field names `close` instead of `close_dollars`). Polymarket US has no history at all, so its live feed has to be recorded going forward.
- **KC@LA live feed (2026-12-03).** 166,000 Polymarket US trades in 5 hours on one game (props, spreads and moneyline only; see the subscription limit below): moneyline 8.4M shares, spreads 1.2M, halves/quarters 0.24M, player props (`astatc-`, e.g. receiving yards) 1.9M shares in 75,000 trades. Player props are a large, unmodelled market family. Polymarket US is now the fastest of the three exchanges on live moneyline moves (see P5.2 in HYPOTHESES); copying it on Kalshi does not pay after spreads and fees.
- **Websocket limit:** 10 subscriptions per connection ("max subscriptions per connection reached"). `pmus_ws.py` opens one connection per 500 markets. Unchanged books are skipped and props are off by default (`--props`), because one game with props was 1.5 GB.
- **GitHub cron** began firing on 2026-12-03, hours late (a recording 21 h late). Record and report jobs now run only from the ticker; scan keeps its cron as a harmless backup (concurrency group).
- **Player props (2026-12-04).** Polymarket US lists full ladders per player (receiving, rushing and passing yards, receptions, touchdowns, first TD, plus fantasy points and game specials); Kalshi lists the same four yardage/reception ladders with history back to Oct 2025 (2025-season prices only per rung via `/historical/markets/{t}/candlesticks`; 2026 games per event via `/series/{s}/events/{e}/candlesticks`). Kalshi pregame prices: no taker edge in either season; overs a little overpriced from 40¢ up (significant in 2026, same direction but not significant in 2025). Pregame flow is 85% over-buying; resting over-sellers earned about +1¢ a contract in 2026, not significant (N13, N13d). Sunday 12-06 snapshot: 901 rungs matched across the two exchanges; US mids sit 3.6¢ under Kalshi on average, but only because US books are 8–18¢ wide; where both books are within 3¢ the gap is 0.1¢. Player codes on US = first 3 letters of first + last name (`josdow` = Josh Downs).
## 5. Mistakes already made once

1. Averaging edge inside each game and then across games is biased and produced fake 8¢ edges. Weight by play or second and bootstrap by game, or take one fixed observation per game.
2. Kalshi's `/markets` list produced fake cross-exchange gaps (see above).
3. A similarity-weighted model drifts toward ordinary games when the target is extreme. Re-weight so the weighted lines match the target (`scan_nfl.tilted`), or better, so weighted results reproduce the market's own prices (`derivs.market_weights`).
4. Thin-market "prices" in history can be empty-book midpoints. Always split results by volume.
