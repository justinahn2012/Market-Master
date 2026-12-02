# Hypothesis ledger

Add a row **before** running a test. Fill in the result after. Never delete a row.
Everything tested up to 2026-12-01 is summarised in `FINDINGS.md`.

| ID | Date | Hypothesis | Data | Pass / kill rule | Result |
|---|---|---|---|---|---|
| N8 | 2026-12-01 | Once the leading team can kneel out the clock, the Polymarket moneyline still sits 1c+ below $1 for 60s+ | 459 NFL games (2025-26), minute mid prices joined to play-by-play | Pass: median gap >=1c held >=60s, leader wins >=99.5%. Kill: gap <1c or leader loses >0.5% | **Killed.** 233 games (pre-play scores; a first pass using post-play scores was wrong). Leader won 233/233. Next-minute price was already 99.5c+ in 90% of games; <=98c in 2.6%. Buying at next-minute price +0.5c after the US fee: mean -0.15c. |
| N1 | 2026-12-01 | Quotes on different ladders of one game (full game, halves, quarters, team totals) are mutually inconsistent enough for a portfolio with a non-negative worst case after fees | Polymarket US snapshot, 13 games, scenario book = every game since 2015 by quarter | Pass: worst case >= 0, or worst >= -1c with EV >= +3c. Kill: none across two weeks of hourly snapshots | First snapshot (2026-12-02 02:00 UTC, 13 games, about 2,700 quotes): best worst case 0 (hold nothing); best EV at a -1c floor +0.21c (MIA@DEN), others under +0.11c. Running hourly. |
