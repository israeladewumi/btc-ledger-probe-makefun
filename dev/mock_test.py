#!/usr/bin/env python3
"""Protocol, determinism and robustness mock test for the probe main.py.

- Runs main.py as a subprocess on practice-window lines twice and
  requires byte-identical output (the grader runs every entry twice
  and rejects differing runs).
- Scores the subprocess decisions with the exact engine and requires
  parity with the research bot (ExactCoreBot, CHAL+probe25).
- Malformed line and blank line: answered with hold, stream stays
  in lockstep.
- Missing-candle scenario: drop the candle that would fill the
  first buy; the bot must still finish with >= 1 filled trade.
- Truncated stream exits cleanly with one output per input.
- Every output line is protocol-valid; runtime is reported.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.expanduser("~/workspace/makefun/btc-ledger-v4/dev"))
sys.path.insert(0, os.path.expanduser("~/workspace/makefun/btc-ledger-v5-2305/dev"))
import data as _data

_KIT = os.path.expanduser(
    "~/workspace/makefun/kit-btc-ledger-probe/"
    "u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit")
if not os.path.isdir(_data.KIT_DIR) and os.path.isdir(_KIT):
    _data.KIT_DIR = _KIT
from data import practice_steps
from engine import Engine
from final_params import FINAL_PARAMS
from sim5 import exact_run

BASE = dict(FINAL_PARAMS)
BASE.update(risk_budget=0.005, pyr_enabled=True, pyr_max=3, pyr_frac=1.0,
            pyr_gain=0.006, br_ret=0.02, brake_dd=0.015, last_entry_step=250)
CHAL = dict(BASE)
CHAL.update(time_exit=120, flatten_step=287, fb_hold=1, rank_first=True,
            fb_dip=-0.001, risk_budget=0.004, pyr_gain=0.004,
            fb_mode="dipquiet", scale_enabled=True, scale_gain=0.015,
            scale_pct=20, qual_mult=2.2, qual_vol_max=0.004, qual_er_min=0.35)
PROBE25 = {**CHAL, "probe_enabled": True, "probe_size": 25}

MAIN = os.environ.get(
    "PROBE_MAIN", os.path.expanduser("~/workspace/makefun/btc-ledger-probe/main.py"))


def lines_of(steps):
    lines = []
    for step in steps:
        for (a, t, o, h, l, c) in step:
            lines.append(json.dumps(
                {"asset": a, "t": t, "open": str(o), "high": str(h),
                 "low": str(l), "close": str(c), "volume": "0"},
                separators=(",", ":")))
    return lines


def run_bot(lines, timeout=120):
    inp = "\n".join(lines) + "\n"
    t0 = time.time()
    proc = subprocess.run([sys.executable, MAIN], input=inp,
                          capture_output=True, text=True, timeout=timeout)
    dt = time.time() - t0
    assert proc.returncode == 0, f"exit {proc.returncode}: {proc.stderr[:500]}"
    assert len(proc.stderr) == 0, f"stderr not empty: {proc.stderr[:200]}"
    outs = proc.stdout.splitlines()
    assert len(outs) == len(lines), f"{len(outs)} outputs vs {len(lines)} inputs"
    for o in outs:
        x = json.loads(o)
        assert set(x.keys()) in ({"action"}, {"action", "pct"}), o
        if x["action"] in ("buy", "sell"):
            assert isinstance(x["pct"], int) and 20 <= x["pct"] <= 100, o
        else:
            assert x["action"] == "hold", o
    return outs, dt


def score_with_decisions(steps, decisions):
    idx = {"i": 0}

    def decide(asset, candle, engine, e, k):
        d = decisions[idx["i"]]
        idx["i"] += 1
        x = json.loads(d)
        return ("hold",) if x["action"] == "hold" else (x["action"], x["pct"])

    eng = Engine(steps)
    score, final, (num, den) = eng.run(decide)
    return score, final, 1 - num / den, eng.trades


def main():
    steps = practice_steps()
    lines = lines_of(steps)
    print(f"practice steps: {len(steps)} lines: {len(lines)}")
    out1, dt = run_bot(lines)
    out2, _ = run_bot(lines)
    assert out1 == out2, "NON-DETERMINISTIC"
    print(f"determinism: byte-identical across two runs (runtime {dt:.2f}s)")
    s, f, dd, tr = score_with_decisions(steps, out1)
    print(f"practice: score={s} F={f / 1e12:.6f} maxDD={dd:.4%} trades={tr}")
    assert tr >= 1, "no filled trade on practice window"
    ref = exact_run(steps, PROBE25)
    assert s == ref["score_pbtc"], \
        f"parity break: subprocess {s} vs research {ref['score_pbtc']}"
    print(f"parity: subprocess score == research bot score ({s})")

    bad = list(lines)
    bad[10] = "not json at all"
    outb, _ = run_bot(bad)
    assert json.loads(outb[10])["action"] == "hold"
    print("edge (malformed line): answered hold, stayed in lockstep")

    blank = list(lines)
    blank[25] = ""
    outbl, _ = run_bot(blank)
    assert json.loads(outbl[25])["action"] == "hold"
    print("edge (blank line): answered hold, stayed in lockstep")

    buy_idx = next(i for i, o in enumerate(out1) if '"buy"' in o)
    buy_asset = json.loads(lines[buy_idx])["asset"]
    drop = next(i for i in range(buy_idx + 1, len(lines))
                if json.loads(lines[i])["asset"] == buy_asset)
    steps_m = []
    pos = 0
    for step in steps:
        ns = []
        for c in step:
            if pos != drop:
                ns.append(c)
            pos += 1
        steps_m.append(ns)
    lines_m = lines_of(steps_m)
    outm, _ = run_bot(lines_m)
    sm, fm, ddm, trm = score_with_decisions(steps_m, outm)
    print(f"missing-candle: dropped line {drop} ({buy_asset} fill candle); "
          f"score={sm} trades={trm}")
    assert trm >= 1, "missing fill candle left the bot tradeless"

    trunc = lines[:100]
    outt, _ = run_bot(trunc)
    print(f"truncated stream: {len(outt)} outputs, clean exit")
    print("ALL MOCK TESTS PASS")


if __name__ == "__main__":
    main()
