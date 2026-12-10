#!/usr/bin/env python3
"""Exact grading for the BTC Ledger probe variant.

Practice window: the shipped probe main.py and the standing v5.1
main.py run as subprocesses through the exact integer Engine.
Walk-forward: tune folds 0-3 and the fresh offset-72/216 boundary
sets scored with the exact-ledger research bot under three configs:
v5.1 (CHAL), CHAL+probe25 (the shipped probe size) and
CHAL+probe35 (the coded default size, kept for the size-choice
evidence). Per-window scores land in results/final-eval-probe.csv.
"""
import csv
import json
import os
import random
import statistics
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
from engine import Engine, run_window
from final_params import FINAL_PARAMS
from sim5 import ExactCoreBot

PROBE_MAIN = os.path.expanduser("~/workspace/makefun/btc-ledger-probe/main.py")
V51_MAIN = os.path.expanduser("~/workspace/makefun/btc-ledger-v5-2305/main.py")

BASE = dict(FINAL_PARAMS)
BASE.update(risk_budget=0.005, pyr_enabled=True, pyr_max=3, pyr_frac=1.0,
            pyr_gain=0.006, br_ret=0.02, brake_dd=0.015, last_entry_step=250)
CHAL = dict(BASE)
CHAL.update(time_exit=120, flatten_step=287, fb_hold=1, rank_first=True,
            fb_dip=-0.001, risk_budget=0.004, pyr_gain=0.004,
            fb_mode="dipquiet", scale_enabled=True, scale_gain=0.015,
            scale_pct=20, qual_mult=2.2, qual_vol_max=0.004, qual_er_min=0.35)
PROBE25 = {**CHAL, "probe_enabled": True, "probe_size": 25}
PROBE35 = {**CHAL, "probe_enabled": True, "probe_size": 35}
CONFIGS = [("v5.1", CHAL), ("probe25", PROBE25), ("probe35", PROBE35)]


def lines_of(steps):
    lines = []
    for step in steps:
        for (a, t, o, h, l, c) in step:
            lines.append(json.dumps(
                {"asset": a, "t": t, "open": str(o), "high": str(h),
                 "low": str(l), "close": str(c), "volume": "0"},
                separators=(",", ":")))
    return lines


def run_subprocess(main_path, lines):
    proc = subprocess.run([sys.executable, main_path],
                          input="\n".join(lines) + "\n",
                          capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stderr[:500]
    outs = proc.stdout.splitlines()
    assert len(outs) == len(lines), f"{len(outs)} vs {len(lines)}"
    return outs


def score_decisions(steps, decisions):
    idx = {"i": 0}

    def decide(asset, candle, engine, e, k):
        d = decisions[idx["i"]]
        idx["i"] += 1
        x = json.loads(d)
        return ("hold",) if x["action"] == "hold" else (x["action"], x["pct"])

    eng = Engine(steps)
    score, final, (num, den) = eng.run(decide)
    return score, final, 1 - num / den, eng.trades


def exact_run(steps, params):
    bot = ExactCoreBot(params)

    def decide(asset, candle, engine, e, k):
        a, t, o, h, l, c = candle
        return bot.on_line(a, t, o, h, l, c)

    r = run_window(steps, decide)
    r["fills"] = [(s, a, sd, kd) for (s, a, sd, kd, *_) in bot.fill_log]
    r["probe_entries"] = bot.core.probe_entries
    return r


def fresh_windows(offset):
    segs = binance_segments()
    wins = []
    for seg in segs:
        for i in range(offset, len(seg) - WINDOW + 1, WINDOW):
            wins.append(seg[i:i + WINDOW])
    wins.sort(key=lambda w: w[0][0][1])
    n = len(wins)
    return wins[2 * n // 3:]


def summarise(scores):
    return dict(
        mean=statistics.mean(scores), med=statistics.median(scores),
        p102=sum(1 for x in scores if x > 1.02) / len(scores),
        p105=sum(1 for x in scores if x > 1.05) / len(scores),
        n102=sum(1 for x in scores if x > 1.02),
    )


def boot(diffs, n=2000, seed=7):
    rng = random.Random(seed)
    m = len(diffs)
    means = sorted(statistics.mean(diffs[rng.randrange(m)] for _ in range(m))
                   for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n)], \
        sum(1 for x in means if x > 0) / n


def main():
    t0 = time.time()
    psteps = practice_steps()
    lines = lines_of(psteps)
    print("=== practice (dev) exact, shipped mains as subprocesses ===")
    prac = {}
    for name, path in (("probe", PROBE_MAIN), ("v5.1", V51_MAIN)):
        outs = run_subprocess(path, lines)
        s, f, dd, tr = score_decisions(psteps, outs)
        prac[name] = s
        print(f"{name}: score={s} F={f / 1e12:.6f} dd={dd * 100:.4f}% trades={tr}")
    ref = exact_run(psteps, PROBE25)
    print(f"probe parity: ExactCoreBot(CHAL+probe25) score={ref['score_pbtc']} "
          f"probe_entries={ref['probe_entries']} fills={ref['fills']}")
    assert ref["score_pbtc"] == prac["probe"], "PARITY BREAK probe"
    print("probe parity PASS")
    ref51 = exact_run(psteps, CHAL)
    assert ref51["score_pbtc"] == prac["v5.1"] == 1013067153792
    print("v5.1 reference parity PASS (1,013,067,153,792)")

    wins = disjoint_windows()
    folds = folds_of(wins, 6)
    sets = [(f"fold{fi}", folds[fi]) for fi in range(4)]
    sets.append(("fresh72", fresh_windows(72)))
    sets.append(("fresh216", fresh_windows(216)))
    rows = []
    print("=== exact walk-forward (ExactCoreBot) ===")
    for sname, ws in sets:
        per = {name: [] for name, _ in CONFIGS}
        probes = {name: 0 for name, _ in CONFIGS}
        for w in ws:
            row = {"set": sname, "start": w[0][0][1]}
            for name, params in CONFIGS:
                r = exact_run(w, params)
                per[name].append(r["score"])
                probes[name] += r["probe_entries"]
                row[name] = r
            rows.append(row)
        line = f"{sname:<9} n={len(ws)} "
        for name, _ in CONFIGS:
            s = summarise(per[name])
            line += (f"{name} mean={s['mean']:.6f} P102={s['p102']:.4f} "
                     f"probes={probes[name]} | ")
        print(line, flush=True)

    def pooled(names):
        sel = [r for r in rows if r["set"] in names]
        out = {}
        for name, _ in CONFIGS:
            out[name] = summarise([r[name]["score"] for r in sel])
        return sel, out

    for label, names in (("tune0-3", ("fold0", "fold1", "fold2", "fold3")),
                         ("fresh72+216", ("fresh72", "fresh216"))):
        sel, out = pooled(names)
        print(f"--- {label} (n={len(sel)}) ---")
        for name, _ in CONFIGS:
            s = out[name]
            print(f"{name}: mean={s['mean']:.6f} med={s['med']:.6f} "
                  f"P102={s['p102']:.4f} ({s['n102']}/{len(sel)}) P105={s['p105']:.4f}")
        for name in ("probe25", "probe35"):
            diffs = [r[name]["score"] - r["v5.1"]["score"] for r in sel]
            lo, hi, pp = boot(diffs)
            print(f"{name} - v5.1: mean={statistics.mean(diffs):+.6f} "
                  f"med={statistics.median(diffs):+.6f} "
                  f"win={sum(1 for d in diffs if d > 0) / len(diffs):.3f} "
                  f"ties={sum(1 for d in diffs if d == 0)} "
                  f"boot95=[{lo:+.6f},{hi:+.6f}] P(diff>0)={pp:.3f}")

    out_csv = os.path.expanduser(
        "~/workspace/makefun/btc-ledger-probe/results/final-eval-probe.csv")
    with open(out_csv, "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["set", "start_ms", "v51_score", "probe25_score",
                     "probe35_score", "d25", "d35", "probe25_entries",
                     "probe35_entries", "probe25_trades", "v51_trades"])
        for r in rows:
            wr.writerow([r["set"], r["start"], r["v5.1"]["score"],
                         r["probe25"]["score"], r["probe35"]["score"],
                         r["probe25"]["score"] - r["v5.1"]["score"],
                         r["probe35"]["score"] - r["v5.1"]["score"],
                         r["probe25"]["probe_entries"],
                         r["probe35"]["probe_entries"],
                         r["probe25"]["trades"], r["v5.1"]["trades"]])
    print(f"wrote {out_csv}")
    print(f"elapsed {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
