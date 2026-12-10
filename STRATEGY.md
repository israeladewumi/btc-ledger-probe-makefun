# BTC Ledger probe variant — strategy and evidence

## Scoring rule

Score = final BTC × (1 − worst drawdown) over 288 fifteen-minute steps,
0.3% fee per fill, 20% minimum trade, at least one filled trade required.
Drawdown is taxed on the whole final balance, so the bot's first job is
not losing: it holds BTC cash by default and trades rarely. The final
window (11–14 Dec 2026) is recorded after entries close; the practice
window's leaderboard top (1.429) is a hindsight rotation optimum and
cannot transfer. Only the top three entries are paid, which is what
makes the tail-versus-mean trade in this variant worth taking.

## The v5.1 base (unchanged)

- **Mandatory round trip.** One 20% round trip in the quietest asset
  that is currently dipping (last return < −0.1%, 48-step volatility
  ≤0.30%), from step 100 and forced by step 220, held **1 step** with a
  2% crash guard. The short, dip-conditioned exposure cuts the
  mandatory trade's adverse drift and variance, which is the median
  window's entire score gap.
- **Trend entries (ETH only, cross-sectional leader).** ETH's 48-step
  (12h) return must exceed 4.75% while every asset is up more than 2%
  over 12h (breadth 3), with trend-strength (≥0.85), efficiency-ratio
  (≥0.25) and volatility-scaled momentum confirmation (z48 ≥ 1.5),
  entered on a pullback dip or a decisive 8-step breakout thrust, and
  only up to step 250. SOL and RAY trend entries are disabled: across
  356 walk-forward windows their strength reverted while ETH episodes
  carried the profit.
- **Sizing.** Fixed risk budget (0.004) divided by stop distance,
  capped at 70%, shrunk by a drawdown governor, and multiplied by 2.2
  in calm, clean-path trends (vol48 ≤0.4%, efficiency ratio ≥0.35),
  where the episode study measured the smallest adverse excursion
  (median MAE −0.84% vs −1.55% at the raw gate).
- **Pyramiding and scale-out.** Winning trends are pyramided with up
  to three full-size adds at new highs after a 0.4% gain. Once a trend
  position is +1.5% in profit, a 20%-of-equity sell banks part of it: the
  banked slice can no longer give back, so the peak-to-exit drawdown
  the score taxes shrinks while the remainder keeps trend exposure.
- **Exits.** Volatility-scaled trailing/entry stops (1.8% minimum
  stop), a shock exit that only fires on losing positions, trend-flip
  and fade exits, a 120-step time exit, flattening at **step 287**
  (the last sell that can still fill), and a 1.5% drawdown brake that
  liquidates and halts trading.
- **Ledger replica.** The bot replicates the engine exactly (next-step
  fills at the open, fee flooring, equity at latest closes), so its
  decisions use the grader's numbers. Pure stdlib, deterministic: no
  clock reads, no randomness.

## The probe module (the one change)

The full trend gate is a right-tail filter: in the event study its
forward 48-step return is mean +1.82% but median −0.22%. A calmer ETH
gate — 48-step return ≥3%, trend strength ≥0.85, efficiency ratio
≥0.35, vol48 ≤0.4%, breadth ≥2 (at least two assets up >2% over 12h),
fast EMA above slow, z48 ≥ 1.2 — has median-positive forwards (+0.37%
median, median adverse excursion −0.62%). The probe buys that earlier,
median-positive part of the move at a small fixed size and only
commits full size when the strict gate confirms:

- **Entry.** ETH only, size = min(25, exposure room, cash), at most 3
  probes per window, no later than step 250, drawdown below the 1.5%
  brake. Probes count against the same 3-entry budget as trend trades.
- **Exits.** Fixed stop 2% below the entry fill; once the probe is
  +2% in profit, a trailing stop 1.2% below the peak close; the same
  losing-position shock exit as trend trades; a 120-step time exit;
  the shared flatten and drawdown brakes apply as usual.
- **Promotion.** If the full trend gate confirms (48-step return
  ≥4.75%, z48 ≥ 1.5, trend strength ≥0.85, efficiency ratio ≥0.25,
  EMA up, breadth 3) or the probe is winning at new highs (gain
  ≥0.4%, at the peak, trend strength ≥0.85), a full risk-sized add
  converts it into an ordinary trend position, with normal stops,
  scale-out and pyramids from there.

## Probe size: 25, chosen by evidence

The research code's coded default probe size is 35, while the
documented tournament variant was measured at 25. Both sizes were run
under the exact v5.1 configuration (ExactCoreBot, CHAL) and compared
with the documented evidence — fresh offset-72+216 pooled mean diff
about −0.000462 and tune-fold P(score > 1.02) roughly double v5.1's
0.4%:

| size | tune P(>1.02) | tune mean diff | fresh 72+216 mean diff |
|---|---|---|---|
| v5.1 (no probe) | 0.42% (1/237) | — | — |
| probe 25 | **0.84% (2/237)** | −0.000366 | **−0.000443** |
| probe 35 | 0.84% (2/237) | −0.000388 | −0.000512 |

Both sizes double the tune right tail under the v5.1 configuration;
size 25 lands closest to the documented fresh cost (−0.000443 vs
−0.000462, within 0.2 bp) and is the size the original fresh-set
measurement used, so 25 ships. Full numbers in `grade.md` and
`results/final-eval-probe.log`.

## The gate exception, stated plainly

Under the expected-score swap gate used for v5.1 (dev score plus
fresh held-out mean and median), the probe **fails**: it costs about
4.4 bp of mean score on untouched fresh windows, with the paired
bootstrap interval entirely below zero, and it does not fire at all
on the practice window (practice score identical to v5.1:
1,013,067,153,792). It ships anyway, as a conscious exception,
because the prize pool pays only the top three: in a final window
with a broad ETH trend that starts below the strict gate, the probe
is on board earlier and roughly doubles the chance of clearing 1.02,
while in a flat final window it costs a few basis points against a
score near 0.9976 that was never going to place. Median behaviour is
unchanged (median fresh diff 0.000000; 8 probe entries across the
238 fresh windows, 23 across the 237 tune windows).

## Honest margins (weakest leg)

The tail doubling rests on very few windows: tune P(>1.02) moves from
1 window to 2 of 237, and the fresh sets contain no window above 1.02
for either bot, so the tail claim is a tune-fold measurement, not a
fresh-set one. If the final 72h has no broad ETH trend, the probe
never fires or stops out small, and this entry scores like v5.1 minus
a few basis points. The practice window gives no evidence either way:
the strict gate fired at step 243 before the probe gate ever passed.
Validation prices are Binance ratios; final prices are Solana DEX
pool recordings (practice pool closes tracked Binance ratios within
0.13–0.16% sd, and the base bot's practice behaviour transferred as
designed).

## Verification

- `dev/final_eval_probe.py` — exact practice scores from the shipped
  mains as subprocesses; exact walk-forward for v5.1 vs probe25 vs
  probe35 on tune folds 0–3 and fresh offset-72/216, with bootstrap.
- `dev/parity_check.py` — shipped logic vs the research bot, decision
  line for decision line, on practice and every graded window; plus
  the probe-off check that the recomposition reproduces v5.1's
  practice score 1,013,067,153,792 exactly.
- `dev/mock_test.py` — subprocess protocol test: exactly one decision
  line per input, byte-identical double run, malformed-line /
  blank-line / missing-candle / truncated-stream robustness.
- Kit determinism rule (two runs must agree on every line) is met by
  construction: `main.py` imports only `json`, `math`, `sys`.
