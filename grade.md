# BTC Ledger probe variant — grading

Exact integer engine throughout for the headline numbers
(`dev/final_eval_probe.py`, `results/final-eval-probe.log`,
`results/final-eval-probe.csv`). Practice scores are from the shipped
`main.py` files run as subprocesses; walk-forward scores use the
exact-ledger research bot after line-level parity with the shipped
file was verified on every graded window (`dev/parity_check.py`,
`results/parity-check.log`). The probe configuration is the v5.1
configuration (CHAL) with the probe module enabled at size 25;
everything else is v5.1 exactly.

## Practice (dev) window — exact

| bot | score (pBTC) | final BTC | worst DD | trades | probe entries |
|---|---|---|---|---|---|
| v5.1 standing | 1,013,067,153,792 | 1.025856 | 1.2467% | 5 | — |
| **probe variant** | **1,013,067,153,792** | **1.025856** | **1.2467%** | **5** | **0** |

The probe never fires on the practice window: the strict trend gate
fires at step 243 before the probe gate ever passes, so the practice
score is identical to v5.1 to the integer. Fills (both bots):
fallback buy 102 / sell 103 (ETH, 1-step hold); trend buy 243;
pyramid add 246; scale-out sell 253; remainder liquidated at the
final close. The practice window therefore provides no evidence for
or against the probe; the case rests entirely on walk-forward.

## Probe-size choice (25 vs coded default 35)

Both sizes run under ExactCoreBot(CHAL) with `probe_enabled=True`,
against the documented evidence (fresh offset-72+216 pooled mean
diff about −0.000462 vs the base; tune P(score > 1.02) roughly
double v5.1's 0.4%):

| size | tune mean | tune P(>1.02) | tune diff vs v5.1 | fresh mean | fresh diff vs v5.1 |
|---|---|---|---|---|---|
| v5.1 | 0.997820 | 0.42% (1/237) | — | 0.997606 | — |
| **probe 25** | 0.997453 | **0.84% (2/237)** | −0.000366 | 0.997163 | **−0.000443** |
| probe 35 | 0.997432 | 0.84% (2/237) | −0.000388 | 0.997094 | −0.000512 |

Both sizes double the tune right tail under the v5.1 configuration.
Size 25 reproduces the documented fresh cost closest (−0.000443 vs
−0.000462, within 0.2 bp; size 35 costs 0.5 bp more than
documented) and matches the size the original fresh-set measurement
used. **Size 25 ships.** Float-sim cross-check agreed with the exact
engine to 6 decimal places on every figure above.

## Walk-forward — exact, per fold (288-step disjoint windows)

| set | n | v5.1 mean | probe25 mean | diff | v5.1 P(>1.02) | probe25 P(>1.02) | probe entries |
|---|---|---|---|---|---|---|---|
| fold 0 | 59 | 0.997537 | 0.996927 | −0.000610 | 0.00% | 0.00% | 4 |
| fold 1 | 59 | 0.997638 | 0.997630 | −0.000008 | 0.00% | 0.00% | 3 |
| fold 2 | 60 | 0.998411 | 0.998046 | −0.000365 | 1.67% | 1.67% | 8 |
| fold 3 | 59 | 0.997683 | 0.997200 | −0.000483 | 0.00% | 1.69% | 8 |
| **tune 0–3** | 237 | 0.997820 | 0.997453 | **−0.000366** | **0.42%** | **0.84%** | 23 |
| fresh offset-72 | 119 | 0.997566 | 0.997365 | −0.000201 | 0.00% | 0.00% | 2 |
| fresh offset-216 | 119 | 0.997645 | 0.996960 | −0.000685 | 0.00% | 0.00% | 6 |
| **fresh 72+216 pooled** | 238 | 0.997606 | 0.997163 | **−0.000443** | 0.00% | 0.00% | 8 |

Pooled diffs (probe25 − v5.1), paired bootstrap 95% CI:
tune −0.000366 [−0.000924, +0.000135], P(diff > 0) = 0.073;
fresh −0.000443 [−0.000860, −0.000128], P(diff > 0) = 0.001.
Median diff is 0.000000 on both sets: the probe changes nothing in
214 of 237 tune windows and 230 of 238 fresh windows (31 probe
entries in 31 windows overall). Where it acts, tune wins/losses are
7/16 with best diff +0.026446 and worst −0.042474; fresh 1/7 with
best +0.000702 and worst −0.032426. The tail gain is one extra tune
window above 1.02 (fold 3, 1.0201) alongside fold 2's big episode
(1.0974 with the probe vs 1.1107 without); P(>1.05) is unchanged at
0.42%. No fresh window exceeds 1.02 for either bot (fresh max
0.999560 both).

## Swap gate

| leg | result |
|---|---|
| dev (practice) score > v5.1 | TIE 1,013,067,153,792 = 1,013,067,153,792 (probe never fires) |
| fresh held-out mean > v5.1 | **FAIL** −0.000443, bootstrap CI entirely negative |
| fresh held-out median ≥ v5.1 | FAIL by −0.000020 (0.997682 vs 0.997702) |

**Verdict: FAIL — shipped as a conscious gate exception.** The
expected-score gate rejects the probe, as it did when the module was
first measured. The exception is justified only by the prize
structure: top-3-only payment makes the doubled right tail
(P(>1.02) 0.42% → 0.84% on tune folds) worth roughly 4.4 bp of mean
score, because a median outcome near 0.9976 places nowhere either
way. This is the user's tournament-risk decision, recorded in
`STRATEGY.md`; nothing in the grading hides the cost.

## Weakest leg (honest margins)

The tail doubling is one window: 1 of 237 becomes 2 of 237, and the
fresh sets — the only boundaries never touched during any selection —
contain no tail window for either bot, so the fresh evidence shows
only the cost side (8 probe entries, 1 win, 7 losses, worst
−0.032426). The probe's worst tune window (−0.042474) shows the
failure mode: a probe that confirms into a full trend position and
then stops out, or consumes entry budget the strict gate would have
used better. If the final 72h is flat, this entry scores like v5.1
minus a few basis points; if it trends broadly from below the strict
gate, the probe is the only mechanism on board early. Validation
prices are Binance ratios; final prices are Solana DEX pool
recordings (practice pool closes tracked Binance ratios within
0.13–0.16% sd, and the base bot's practice behaviour transferred as
designed).

## Verification

- **Parity** (`results/parity-check.log`): shipped `main.py` as a
  subprocess matches ExactCoreBot(CHAL+probe25) decision line for
  decision line on the practice window, exact integer score
  1,013,067,153,792. In-process, the shipped logic matches the
  research bot on **475/475** graded windows (tune 0–3 + fresh
  72/216), including all 31 probe-fired windows.
- **Probe-off sanity** (`results/parity-check.log`): the shipped
  logic with the probe module disabled reproduces v5.1's practice
  score **1,013,067,153,792** exactly and matches ExactCoreBot(CHAL)
  line for line on practice plus 60/60 tune windows — the
  recomposition did not drift from the v5.1 base.
- **Mock test** (`results/mock-test.log`): byte-identical double
  run, subprocess score == research bot, malformed and blank lines
  answered with hold in lockstep, missing fill candle still finishes
  with 5 trades (score 1,013,403,206,041), truncated stream clean,
  ~0.5s runtime. ALL PASS.
- **Determinism**: `main.py` imports only `json`, `math`, `sys`; no
  clock, no randomness, no network.
