#!/usr/bin/env python3
"""Parity proof for the recomposed probe main.py.

1. Practice: shipped main.py as a subprocess must score the exact
   integer score of the research bot ExactCoreBot(CHAL+probe25),
   with identical decision lines.
2. Walk-forward: the shipped logic (imported in-process) must emit
   decision lines identical to ExactCoreBot(CHAL+probe25) on every
   tune fold 0-3 and fresh offset-72/216 window.
3. Probe-off sanity: the same shipped logic with the probe module
   disabled must reproduce v5.1's practice score 1,013,067,153,792
   and match ExactCoreBot(CHAL) line for line on the practice
   window and the first 60 tune windows. That is the check that
   the recomposition did not drift from the v5.1 base.
"""
import importlib.util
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
from data import WINDOW, binance_segments, disjoint_windows, folds_of, practice_steps
from engine import Engine
from final_params import FINAL_PARAMS
from sim5 import ExactCoreBot

MAIN = os.path.expanduser("~/workspace/makefun/btc-ledger-probe/main.py")
_spec = importlib.util.spec_from_file_location("probe_main", MAIN)
pm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pm)

BASE = dict(FINAL_PARAMS)
BASE.update(risk_budget=0.005, pyr_enabled=True, pyr_max=3, pyr_frac=1.0,
            pyr_gain=0.006, br_ret=0.02, brake_dd=0.015, last_entry_step=250)
CHAL = dict(BASE)
CHAL.update(time_exit=120, flatten_step=287, fb_hold=1, rank_first=True,
            fb_dip=-0.001, risk_budget=0.004, pyr_gain=0.004,
            fb_mode="dipquiet", scale_enabled=True, scale_gain=0.015,
            scale_pct=20, qual_mult=2.2, qual_vol_max=0.004, qual_er_min=0.35)
PROBE25 = {**CHAL, "probe_enabled": True, "probe_size": 25}
V51_SCORE = 1013067153792


def render(decision):
    if decision[0] == "hold":
        return '{"action":"hold"}'
    return json.dumps({"action": decision[0], "pct": decision[1]},
                      separators=(",", ":"))


def research_lines(steps, params):
    bot = ExactCoreBot(params)
    return [render(bot.on_line(a, t, o, h, l, c))
            for step in steps for (a, t, o, h, l, c) in step]


def shipped_lines(steps, overrides=None):
    feed = pm.Feed(overrides)
    return [render(feed.feed_line(a, t, o, h, l, c))
            for step in steps for (a, t, o, h, l, c) in step], feed


def score_decisions(steps, decisions):
    idx = {"i": 0}

    def decide(asset, candle, engine, e, k):
        d = decisions[idx["i"]]
        idx["i"] += 1
        x = json.loads(d)
        return ("hold",) if x["action"] == "hold" else (x["action"], x["pct"])

    eng = Engine(steps)
    score, final, (num, den) = eng.run(decide)
    return score, eng.trades


def fresh_windows(offset):
    segs = binance_segments()
    wins = []
    for seg in segs:
        for i in range(offset, len(seg) - WINDOW + 1, WINDOW):
            wins.append(seg[i:i + WINDOW])
    wins.sort(key=lambda w: w[0][0][1])
    n = len(wins)
    return wins[2 * n // 3:]


def first_diff(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i, x, y
    return None


def main():
    t0 = time.time()
    psteps = practice_steps()
    lines = [json.dumps({"asset": a, "t": t, "open": str(o), "high": str(h),
                         "low": str(l), "close": str(c), "volume": "0"},
                        separators=(",", ":"))
             for step in psteps for (a, t, o, h, l, c) in step]
    proc = subprocess.run([sys.executable, MAIN],
                          input="\n".join(lines) + "\n",
                          capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stderr[:500]
    outs = proc.stdout.splitlines()
    s, tr = score_decisions(psteps, outs)
    ref = research_lines(psteps, PROBE25)
    print(f"practice subprocess: score={s} trades={tr}")
    assert outs == ref, f"practice line mismatch: {first_diff(outs, ref)}"
    print("practice: subprocess lines == ExactCoreBot(CHAL+probe25) lines; "
          "exact integer score parity PASS")

    off, _ = shipped_lines(psteps, {"probe_on": False})
    s_off, tr_off = score_decisions(psteps, off)
    ref_off = research_lines(psteps, CHAL)
    print(f"probe-off practice: score={s_off} trades={tr_off}")
    assert s_off == V51_SCORE, f"probe-off score {s_off} != {V51_SCORE}"
    assert off == ref_off, f"probe-off line mismatch: {first_diff(off, ref_off)}"
    print("probe-off: reproduces v5.1 practice score 1,013,067,153,792; "
          "lines == ExactCoreBot(CHAL)")

    wins = disjoint_windows()
    folds = folds_of(wins, 6)
    tune = folds[0] + folds[1] + folds[2] + folds[3]
    fresh = fresh_windows(72) + fresh_windows(216)
    allw = tune + fresh
    bad = 0
    probe_windows = 0
    for i, w in enumerate(allw):
        mine, feed = shipped_lines(w)
        if feed.strategy.probes:
            probe_windows += 1
        refw = research_lines(w, PROBE25)
        if mine != refw:
            bad += 1
            print(f"window {i}: MISMATCH {first_diff(mine, refw)}")
    print(f"walk-forward line parity (probe on): {len(allw) - bad}/{len(allw)} "
          f"windows identical; probe fired in {probe_windows} windows")
    assert bad == 0

    bad_off = 0
    for i, w in enumerate(tune[:60]):
        mine, _ = shipped_lines(w, {"probe_on": False})
        refw = research_lines(w, CHAL)
        if mine != refw:
            bad_off += 1
            print(f"probe-off window {i}: MISMATCH {first_diff(mine, refw)}")
    print(f"probe-off line parity: {60 - bad_off}/60 tune windows identical")
    assert bad_off == 0
    print(f"ALL PARITY CHECKS PASS (elapsed {time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
