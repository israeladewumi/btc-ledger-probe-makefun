# BTC Ledger — probe variant (tournament tail)

[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/israeladewumi/btc-ledger-probe-makefun/rank.svg)](https://make.fun)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/israeladewumi/btc-ledger-probe-makefun/reward.svg)](https://make.fun)

Entry for the [make.fun](https://make.fun) bounty **"BTC Ledger: Trade 14
Assets, Keep the Most BTC"** — a 72-hour paper-trading contest over 288
fifteen-minute steps in ETH/SOL/RAY quoted against BTC, scored by
`final BTC × (1 − worst drawdown)`.

`main.py` is the v5.1 capital-preservation bot plus one deliberate
change: a staged 25% ETH probe entry at a calmer trend gate, promoted
to a full trend position when the strict gate confirms. The base bot
holds BTC by default, takes one minimal round trip in the quietest
currently-dipping asset (held one step) to satisfy the ≥1 filled-trade
rule, and compounds only in confirmed broad ETH trends (48-step return
above 4.75% with every asset up more than 2% over 12h, cross-sectional
leader only), sized by a fixed risk budget over stop distance with a
2.2× multiplier in calm, clean-path trends, pyramided at new highs, and
partly banked at +1.5% profit so the drawdown tax on the peak shrinks.
Exits protect the drawdown factor: volatility-scaled stops, a
losing-position-only shock exit, trend-flip and fade exits, a 120-step
time exit, flattening at step 287, and a 1.5% drawdown brake.

The probe buys the earlier, median-positive part of ETH strength that
the strict gate skips. Measured on the exact engine it roughly doubles
the right tail — tune-fold P(score > 1.02) rises from 0.42% to 0.84% —
at a mean cost of about 4.4 bp on untouched fresh windows. That is a
losing trade for expected score and a winning one for a top-3-only
prize pool, which is exactly the bet this variant makes. The full
evidence, the probe-size choice (25 over the coded default 35), and
the honest margins are in [STRATEGY.md](STRATEGY.md); exact grading
tables are in [grade.md](grade.md).

## Run

```bash
python3 main.py < candles.ndjson > decisions.ndjson
```

Reads newline-delimited candle JSON on stdin (`agent-fun/btc-ledger/v1`),
writes exactly one decision per line on stdout. Python 3 stdlib only
(`json`, `math`, `sys`), deterministic: no clock reads, no randomness,
no network.

## Layout

- `main.py` — the entry (standalone, shipped configuration as typed literals)
- `STRATEGY.md` — v5.1 base, probe module, gate-exception rationale with numbers
- `grade.md` — exact grading: practice parity, walk-forward, probe-size evidence, verification
- `dev/` — grading scripts: exact evaluation (`final_eval_probe.py`),
  line-level parity proof (`parity_check.py`), protocol mock test
  (`mock_test.py`), probe configuration record (`params_probe.json`)
- `results/` — evaluation logs and per-window CSV

MIT licensed.
