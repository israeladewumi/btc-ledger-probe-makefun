#!/usr/bin/env python3
"""BTC Ledger probe variant for the make.fun bounty
"BTC Ledger: Trade 14 Assets, Keep the Most BTC"
(u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).

Wire protocol agent-fun/btc-ledger/v1: one JSON candle per stdin line
(ETH, SOL and RAY, prices in pBTC quoted against BTC) and exactly one
decision line back per input line: {"action":"hold"} or
{"action":"buy"|"sell","pct":N} with whole-number N between 20 and 100.

The contest scores final BTC multiplied by (1 - worst drawdown) over
288 fifteen-minute steps with a 0.3% fee on every fill and a 20%
minimum trade size. Because drawdown is charged against the whole
ending balance, this entry spends most of its life in BTC cash. It
places a single minimal round trip to satisfy the filled-trade rule,
choosing whichever asset is quietest while already dipping and
holding it for just one step, so the compulsory trade carries as
little drift and variance as the rules allow.

Real risk is taken only in broad, confirmed ETH uptrends: the 48-step
(12h) return must clear 4.75% while all three assets are up more than
2% over the same span, ETH must lead the cross-section in
volatility-scaled momentum, and entries are timed on a pullback dip
or a decisive eight-step thrust, no later than step 250. SOL and RAY
trend entries stay switched off; across the walk-forward windows
their strength faded while ETH episodes paid. Position size comes
from a fixed risk budget divided by the stop distance, doubled and a
bit more (2.2x) when volatility is low and the path is efficient,
the regime where measured adverse excursion was smallest. Winners
are pyramided at new highs after a 0.4% gain, and a fifth of the
position is banked once it is 1.5% ahead, because banked profit can
no longer be handed back into the drawdown the score taxes. Exits
are volatility-scaled trailing and entry stops (1.8% floor), a shock
exit armed only while a position is losing, trend-flip and fade
exits, a 120-step time exit, flattening at step 287 (the last step
whose sell can still fill), and a drawdown governor with a 1.5%
brake that shrinks and then halts trading as losses deepen.

On top of that base sits the probe module, the reason this variant
exists. The full trend gate is a right-tail filter: its median
forward return is negative and only its tail pays. A calmer ETH gate
(48-step return at least 3%, trend strength at least 0.85, efficiency
ratio at least 0.35, 48-step volatility at most 0.4%, at least two
assets up over 2%, fast EMA above slow, volatility-scaled momentum
at least 1.2) has median-positive forwards, so the bot buys a small
25% probe there first, guarded by a fixed 2% stop and a 1.2% peak
trail once it is 2% ahead. If the full trend gate then confirms, or
the probe is winning at new highs, a full risk-sized add promotes it
to an ordinary trend position with the usual stops and pyramids.
Measured exactly, the probe roughly doubles the chance of a score
above 1.02 on the tune folds (0.42% to 0.84%) at a mean cost of
about 4.4 bp on untouched fresh windows. That trade fails an
expected-score swap gate; it is shipped deliberately as a
tournament-tail choice, because only the top three entries are paid.
Evidence and the full grading live in STRATEGY.md and grade.md.

The ledger below mirrors the grading engine integer for integer
(next-step fills at the open, floored fees, equity marked at the
latest closes), so every decision is made on the grader's own
numbers. Standard library only, fully deterministic: nothing here
reads a clock, rolls dice, or touches the network.
"""
import json
import math
import sys

PBTC = 10 ** 12
ASSETS = ("ETH", "SOL", "RAY")
WINDOW_STEPS = 288
SQRT24 = math.sqrt(24.0)
SQRT48 = math.sqrt(48.0)
SQRT8 = math.sqrt(8.0)

CFG = dict(
    warm=48,
    # compulsory round trip: dip-timed, quietest dipping asset, 1 step
    fb_from=100,
    fb_force=220,
    fb_vol_cap=0.0030,
    fb_dip=-0.001,
    fb_hold=1,
    fb_guard=0.02,
    # broad-trend entry gates (12h return trigger, ETH only in effect)
    ts_floor=0.85,
    er_floor=0.25,
    r48_need={"ETH": 0.0475, "SOL": 0.05, "RAY": 0.06},
    z_floor=1.5,
    breadth_need=3,
    breadth_bar=0.02,
    leader_only=True,
    vol_cap=0.006,
    # sizing: risk budget over stop distance, drawdown-governed
    risk_budget=0.004,
    asset_mult={"ETH": 1.0, "SOL": 0.0, "RAY": 0.0},
    size_cap=70,
    exposure_cap=0.90,
    gov_tiers=((0.01, 1.0), (0.02, 0.7), (0.03, 0.45)),
    # exits
    stop_k=5.0,
    stop_lo=0.018,
    stop_hi=0.035,
    shock_k=3.0,
    shock_abs=0.012,
    shock_gain_cap=0.0,
    shock4_bar=-9.0,
    z_fade=0.5,
    time_exit=120,
    flatten_step=287,
    last_entry=250,
    # pyramiding, rotation, re-entry discipline
    pyr_on=True,
    pyr_gain=0.004,
    pyr_max=3,
    pyr_frac=1.0,
    rot_on=True,
    rot_margin=1.0,
    # banking part of a winner and quality-scaled size
    scale_on=True,
    scale_gain=0.015,
    scale_pct=20,
    qual_mult=2.2,
    qual_vol_cap=0.004,
    qual_er_floor=0.35,
    # probe module: small staged entry at the calmer ETH gate
    probe_on=True,
    probe_r48=0.03,
    probe_ts=0.85,
    probe_breadth=2,
    probe_z=1.2,
    probe_er=0.35,
    probe_vol_cap=0.004,
    probe_size=25,
    probe_stop=0.02,
    probe_trail_gain=0.02,
    probe_trail=0.012,
    probe_time=120,
    probe_max=3,
    probe_confirm=True,
    # portfolio brake and entry discipline
    brake_dd=0.015,
    brake_cooldown=48,
    brake2_dd=0.035,
    max_entries=3,
    cooldown=24,
)


def _marked(qty, price):
    return qty * price // PBTC


def _net_of_fee(x):
    return x * 9970 // 10000


class Position:
    """Bookkeeping for one asset's open (or last) trade."""

    __slots__ = ("opened_step", "opened_px", "peak_px", "kind",
                 "cool_until", "adds", "stop_z", "why_out", "banked")

    def __init__(self):
        self.opened_step = -10 ** 9
        self.opened_px = 0.0
        self.peak_px = 0.0
        self.kind = None
        self.cool_until = -1
        self.adds = 0
        self.stop_z = None
        self.why_out = None
        self.banked = False


class Strategy:
    """Decision logic with no ledger of its own.

    The Feed class further down owns cash, quantities, fills and
    equity; it reports fills, expired orders and step-close equity
    back into this object. Feature snapshots arrive per line and
    respect stream order: when ETH's line of a step is decided, SOL
    and RAY still show the previous step, exactly as the grader's
    stream presents them.
    """

    def __init__(self, overrides=None):
        cfg = dict(CFG)
        if overrides:
            cfg.update(overrides)
        self.cfg = cfg
        self.pos = {a: Position() for a in ASSETS}
        self.eq_peak = 1.0
        self.eq_step = 1.0
        self.brake_until = -1
        self.brake2_hit = False
        self.entries = 0
        self.probes = 0
        self.fb_state = 0
        self.fb_bought_step = -1
        self.rot_asset = None
        self.rot_until = -1

    # -- reports from the ledger ---------------------------------------
    def note_step_equity(self, eq):
        self.eq_step = float(eq)
        if self.eq_step > self.eq_peak:
            self.eq_peak = self.eq_step

    def note_fill(self, asset, side, fill_px, step, kind, closed=False):
        p = self.pos[asset]
        if side == "buy":
            if p.kind is None:
                p.opened_step = step
                p.opened_px = float(fill_px)
                p.peak_px = float(fill_px)
                p.kind = kind
                p.adds = 0
                p.banked = False
            else:
                p.adds += 1
        elif closed:
            was_fb = p.kind == "fallback"
            p.kind = None
            p.cool_until = step + self.cfg["cooldown"]
            if was_fb and self.fb_state == 1:
                self.fb_state = 2

    def note_expired(self, asset, kind):
        if kind == "fallback" and self.fb_state == 1:
            self.fb_state = 0

    # -- small helpers ---------------------------------------------------
    def stop_width(self, vol):
        cfg = self.cfg
        if vol is None:
            return cfg["stop_lo"]
        return min(max(cfg["stop_k"] * vol, cfg["stop_lo"]), cfg["stop_hi"])

    def gov_factor(self, dd):
        cfg = self.cfg
        factor = 1.0
        for thresh, mult in cfg["gov_tiers"]:
            if dd >= thresh:
                factor = mult
        if dd >= cfg["brake_dd"]:
            return 0.0
        return factor

    def breadth(self, snaps):
        bar = self.cfg["breadth_bar"]
        count = 0
        for a in ASSETS:
            s = snaps.get(a)
            if s is not None and s["r48"] is not None and s["r48"] > bar:
                count += 1
        return count

    def z_rank(self, snaps, asset):
        mine = snaps[asset]["z"]
        if mine is None:
            return 99
        rank = 0
        for a in ASSETS:
            if a == asset:
                continue
            s = snaps.get(a)
            if s is not None and s["z"] is not None and s["z"] > mine:
                rank += 1
        return rank

    def asset_mult(self, asset):
        return self.cfg["asset_mult"][asset]

    def sized(self, asset, vol, dd, room_pct, cash_pct, frac=1.0, quality=False):
        cfg = self.cfg
        stop = self.stop_width(vol)
        raw = cfg["risk_budget"] * self.asset_mult(asset) * frac / stop * 100.0
        if quality:
            # Calm, efficient trends showed the shallowest adverse
            # excursion in the episode study, so the same drawdown
            # budget is allowed to carry more exposure there.
            raw *= cfg["qual_mult"]
        raw *= self.gov_factor(dd)
        size = int(raw)
        size = max(20, min(size, cfg["size_cap"]))
        size = min(size, room_pct, cash_pct)
        return size if size >= 20 else None

    def shock_hit(self, snap, gain):
        cfg = self.cfg
        vol = snap["vol"]
        return (
            vol is not None
            and snap["r1"] <= -cfg["shock_k"] * vol
            and snap["r1"] <= -cfg["shock_abs"]
            and gain <= cfg["shock_gain_cap"]
        )

    # -- entry side -------------------------------------------------------
    def verdict(self, asset, snap, snaps, port):
        """Return ("hold",), ("buy", pct, kind) or ("sell", pct)."""
        cfg = self.cfg
        step = port["step"]
        p = self.pos[asset]
        px = snap["px"]
        holding = port["holding"][asset]
        if holding and px > p.peak_px:
            p.peak_px = px
        peak_ref = max(self.eq_peak, self.eq_step)
        dd = 1.0 - port["E"] / peak_ref if peak_ref > 0 else 0.0
        # Room left under the exposure cap, net of buys already
        # queued this step, so same-step entries cannot each spend
        # the whole cap.
        room_pct = int(
            (cfg["exposure_cap"] - port["invested_frac"]
             - port.get("pending_frac", 0.0)) * 100
        )
        cash_pct = port["cash_pct"]

        if holding and p.kind == "fallback":
            if p.opened_px > 0 and px < p.opened_px * (1.0 - cfg["fb_guard"]):
                p.why_out = "fallback_stop"
                return ("sell", 100)
            if step >= self.fb_bought_step + cfg["fb_hold"]:
                p.why_out = "fallback"
                return ("sell", 100)
            return ("hold",)

        if holding:
            return self.exit_verdict(asset, snap, snaps, port, p, dd,
                                     room_pct, cash_pct)

        if step < cfg["warm"]:
            return ("hold",)

        # Compulsory round trip: the quietest asset that is dipping
        # right now, or the quietest overall once the forced step
        # arrives. Twenty percent, held one step.
        if port["trades"] == 0 and self.fb_state == 0 and step >= cfg["fb_from"]:
            vols = {}
            for a in ASSETS:
                s = snaps.get(a)
                if s is not None and s["vol"] is not None:
                    vols[a] = s["vol"]
            if vols:
                forced = step >= cfg["fb_force"]
                if not forced:
                    dipping = {a: v for a, v in vols.items()
                               if snaps[a]["r1"] < cfg["fb_dip"]}
                    quiet = min(dipping, key=dipping.get) if dipping else None
                    if (quiet is not None and asset == quiet
                            and vols[quiet] <= cfg["fb_vol_cap"]):
                        self.fb_state = 1
                        self.fb_bought_step = step
                        return ("buy", 20, "fallback")
                else:
                    quiet = min(vols, key=vols.get)
                    if (asset == quiet
                            and (snap["r1"] < cfg["fb_dip"] or forced)
                            and (vols[quiet] <= cfg["fb_vol_cap"] or forced)):
                        self.fb_state = 1
                        self.fb_bought_step = step
                        return ("buy", 20, "fallback")

        if self.entries >= cfg["max_entries"]:
            return ("hold",)
        if step <= self.brake_until or self.brake2_hit:
            return ("hold",)
        if step <= p.cool_until:
            return ("hold",)
        if room_pct < 20 or cash_pct < 20:
            return ("hold",)
        if self.gov_factor(dd) <= 0:
            return ("hold",)

        z, ts, er, r48 = snap["z"], snap["ts"], snap["er"], snap["r48"]
        if z is None or ts is None or er is None or r48 is None:
            return ("hold",)
        vol = snap["vol"]
        rot_ok = self.rot_asset == asset and step <= self.rot_until

        # Full trend entry: a large 12h gain in a market where every
        # asset is already rising, with a volatility-scaled momentum
        # floor so the gain is not just high-volatility noise, timed
        # on a pullback dip or a decisive eight-step thrust.
        r_need = cfg["r48_need"][asset]
        if p.stop_z is not None:
            r_need = r_need + 0.01
        r8 = snap["r8"]
        timed = (r8 is not None and r8 < 0) or (r8 is not None and r8 >= 0.01)
        trend_ok = (
            step <= cfg["last_entry"]
            and ts >= cfg["ts_floor"]
            and er >= cfg["er_floor"]
            and snap["up"]
            and self.breadth(snaps) >= cfg["breadth_need"]
            and r48 >= r_need
            and z >= cfg["z_floor"]
            and timed
        )
        if trend_ok and cfg["leader_only"] and not rot_ok:
            trend_ok = self.z_rank(snaps, asset) == 0
        if trend_ok and vol is not None and vol > cfg["vol_cap"]:
            trend_ok = False
        if trend_ok and self.asset_mult(asset) <= 0:
            trend_ok = False
        if trend_ok:
            quality = (vol is not None and vol <= cfg["qual_vol_cap"]
                       and er >= cfg["qual_er_floor"])
            size = self.sized(asset, vol, dd, room_pct, cash_pct,
                              quality=quality)
            if size is not None:
                self.entries += 1
                p.stop_z = None
                if rot_ok:
                    self.rot_asset = None
                return ("buy", size, "trend")

        # Probe entry: ETH at the calmer gate. The event study found
        # this gate's forwards median-positive (about +0.37% median
        # over 48 steps, median adverse excursion -0.62%) where the
        # full gate is right-tail only, so a small position goes on
        # first and is promoted only when the trend confirms.
        if (
            cfg["probe_on"] and asset == "ETH"
            and self.probes < cfg["probe_max"]
            and step <= cfg["last_entry"]
            and r48 >= cfg["probe_r48"] and ts >= cfg["probe_ts"]
            and er >= cfg["probe_er"] and snap["up"]
            and z >= cfg["probe_z"]
            and self.breadth(snaps) >= cfg["probe_breadth"]
            and (vol is None or vol <= cfg["probe_vol_cap"])
            and dd < cfg["brake_dd"]
        ):
            size = min(cfg["probe_size"], room_pct, cash_pct)
            if size >= 20:
                self.entries += 1
                self.probes += 1
                p.stop_z = None
                return ("buy", size, "probe")
        return ("hold",)


    # -- exit side --------------------------------------------------------
    def exit_verdict(self, asset, snap, snaps, port, p, dd, room_pct, cash_pct):
        cfg = self.cfg
        step = port["step"]
        px = snap["px"]
        vol = snap["vol"]

        def bail(reason, with_z=None):
            p.why_out = reason
            if with_z is not None:
                p.stop_z = with_z
            return ("sell", 100)

        if step >= cfg["flatten_step"]:
            return bail("flatten")
        if dd >= cfg["brake2_dd"]:
            self.brake2_hit = True
            self.brake_until = WINDOW_STEPS + 1
            return bail("brake2", snap["z"])
        if dd >= cfg["brake_dd"]:
            self.brake_until = max(self.brake_until, step + cfg["brake_cooldown"])
            return bail("brake", snap["z"])

        if p.kind == "probe":
            return self.probe_exit(asset, snap, snaps, p, step, dd,
                                   room_pct, cash_pct)

        # Trend position exits. The stop distance follows current
        # volatility inside a fixed band; the trailing leg measures
        # give-back from the best close since entry, the entry leg
        # measures loss from the fill.
        stop = self.stop_width(vol)
        gain = px / p.opened_px - 1.0 if p.opened_px > 0 else 0.0
        if cfg["scale_on"] and not p.banked and gain >= cfg["scale_gain"]:
            # Bank part of the win: the sold slice cannot give back,
            # so the peak-to-exit drawdown the score taxes shrinks
            # while the rest keeps riding the trend.
            p.banked = True
            p.why_out = "scale_out"
            return ("sell", cfg["scale_pct"])
        if p.peak_px > 0 and px < p.peak_px * (1.0 - stop):
            return bail("trail_stop", snap["z"])
        if p.opened_px > 0 and px < p.opened_px * (1.0 - stop):
            return bail("entry_stop", snap["z"])
        if self.shock_hit(snap, gain):
            return bail("shock", snap["z"])
        if snap["r4"] is not None and snap["r4"] <= cfg["shock4_bar"]:
            return bail("shock4", snap["z"])
        if not snap["up"]:
            return bail("ema_flip", snap["z"])
        if (snap["z"] is not None and snap["z"] < cfg["z_fade"]
                and snap["r8"] is not None and snap["r8"] < 0):
            return bail("z_fade", snap["z"])
        if step - p.opened_step >= cfg["time_exit"]:
            return bail("time_exit")

        # Rotation: hand the slot to a clearly stronger trend when
        # this one is fading.
        if cfg["rot_on"] and snap["z"] is not None:
            best_a, best_z = None, None
            for a in ASSETS:
                if a == asset:
                    continue
                s = snaps.get(a)
                if s is not None and s["z"] is not None:
                    if best_z is None or s["z"] > best_z:
                        best_a, best_z = a, s["z"]
            faded = (snap["ts"] is not None and snap["ts"] < cfg["ts_floor"]) or (
                snap["r8"] is not None and snap["r8"] < 0
            )
            if (
                best_a is not None and best_z >= cfg["z_floor"]
                and best_z >= snap["z"] + cfg["rot_margin"] and faded
                and not port["holding"][best_a]
                and self.asset_mult(best_a) > 0
            ):
                self.rot_asset = best_a
                self.rot_until = step + 4
                return bail("rotation", snap["z"])

        # Pyramid: full-size adds into a winner making new highs.
        if (
            cfg["pyr_on"] and p.adds < cfg["pyr_max"]
            and snap["ts"] is not None and snap["ts"] >= cfg["ts_floor"]
            and snap["z"] is not None and snap["z"] >= cfg["z_floor"] - 0.3
            and p.opened_px > 0 and px >= p.opened_px * (1.0 + cfg["pyr_gain"])
            and px >= p.peak_px * 0.999 and step <= cfg["last_entry"]
            and self.gov_factor(dd) > 0
        ):
            quality = (vol is not None and vol <= cfg["qual_vol_cap"]
                       and snap["er"] is not None
                       and snap["er"] >= cfg["qual_er_floor"])
            size = self.sized(asset, vol, dd, room_pct, cash_pct,
                              frac=cfg["pyr_frac"], quality=quality)
            if size is not None:
                return ("buy", size, "trend")
        return ("hold",)

    def probe_exit(self, asset, snap, snaps, p, step, dd, room_pct, cash_pct):
        cfg = self.cfg
        px = snap["px"]
        vol = snap["vol"]

        def bail(reason, with_z=None):
            p.why_out = reason
            if with_z is not None:
                p.stop_z = with_z
            return ("sell", 100)

        # Episode-study exits: the 2% entry stop survives the median
        # adverse excursion that killed tighter stops, and once the
        # probe is 2% ahead a 1.2% peak trail locks in the gain the
        # drawdown factor would otherwise tax on the way back down.
        gain = px / p.opened_px - 1.0 if p.opened_px > 0 else 0.0
        if p.opened_px > 0 and px < p.opened_px * (1.0 - cfg["probe_stop"]):
            return bail("probe_stop", snap["z"])
        if (
            gain >= cfg["probe_trail_gain"] and p.peak_px > 0
            and px < p.peak_px * (1.0 - cfg["probe_trail"])
        ):
            return bail("probe_trail", snap["z"])
        if self.shock_hit(snap, gain):
            return bail("probe_shock", snap["z"])
        if step - p.opened_step >= cfg["probe_time"]:
            return bail("probe_time")

        # Promotion: the full trend gate confirms, or the probe is
        # winning at new highs. Either way a full risk-sized add
        # turns it into an ordinary trend position from here on.
        confirmed = (
            cfg["probe_confirm"]
            and snap["r48"] is not None
            and snap["r48"] >= cfg["r48_need"][asset]
            and snap["z"] is not None and snap["z"] >= cfg["z_floor"]
            and snap["ts"] is not None and snap["ts"] >= cfg["ts_floor"]
            and snap["er"] is not None and snap["er"] >= cfg["er_floor"]
            and snap["up"]
            and self.breadth(snaps) >= cfg["breadth_need"]
        )
        winning = (
            cfg["pyr_on"] and gain >= cfg["pyr_gain"]
            and p.peak_px > 0 and px >= p.peak_px * 0.999
            and snap["ts"] is not None and snap["ts"] >= cfg["ts_floor"]
        )
        if (confirmed or winning) and step <= cfg["last_entry"] \
                and self.gov_factor(dd) > 0 \
                and self.asset_mult(asset) > 0:
            size = self.sized(asset, vol, dd, room_pct, cash_pct)
            if size is not None:
                p.kind = "trend"
                p.why_out = None
                return ("buy", size, "trend")
        return ("hold",)


class Feed:
    """Streaming ledger replica that drives the Strategy.

    Cash, quantities and queued orders are kept in integer pBTC
    exactly as the grader's engine keeps them: a decision made on
    step k fills at step k+1's open with a floored 0.3% fee, equity
    is cash plus holdings marked at the latest closes, and an order
    whose fill candle never arrives expires unfilled.
    """

    def __init__(self, overrides=None):
        self.strategy = Strategy(overrides)
        self.cash = PBTC
        self.qty = {a: 0 for a in ASSETS}
        self.latest = {}
        self.queued = {a: None for a in ASSETS}
        self.closes = {a: [] for a in ASSETS}
        self.log_closes = {a: [] for a in ASSETS}
        self.returns = {a: [] for a in ASSETS}
        self.ema_fast = {a: None for a in ASSETS}
        self.ema_slow = {a: None for a in ASSETS}
        self.snaps = {}
        self.cur_t = None
        self.step = -1
        self.last_equity = PBTC
        self.trades = 0
        self.k_fast = 2.0 / 9.0
        self.k_slow = 2.0 / 33.0

    def equity(self):
        total = self.cash
        for a in ASSETS:
            if a in self.latest and self.qty[a]:
                total += _marked(self.qty[a], self.latest[a])
        return total

    def _settle(self, asset, open_px):
        order = self.queued[asset]
        if order is None:
            return
        self.queued[asset] = None
        side, amount, decided_step, kind = order
        if self.step != decided_step + 1:
            self.strategy.note_expired(asset, kind)
            return
        if side == "buy":
            bought = _net_of_fee(amount) * PBTC // open_px
            if bought == 0:
                self.strategy.note_expired(asset, kind)
                return
            self.cash -= amount
            self.qty[asset] += bought
            self.trades += 1
            self.strategy.note_fill(asset, "buy", open_px / PBTC,
                                    self.step, kind)
        else:
            if amount == 0:
                return
            self.qty[asset] -= amount
            self.cash += _net_of_fee(_marked(amount, open_px))
            self.trades += 1
            self.strategy.note_fill(asset, "sell", open_px / PBTC,
                                    self.step, None,
                                    closed=self.qty[asset] == 0)

    def _snapshot(self, asset, close_int):
        logc = self.log_closes[asset]
        rets = self.returns[asset]
        s = len(logc) - 1

        def lag(k):
            return logc[s] - logc[s - k] if s >= k else None

        vol = None
        er = None
        if s >= 48:
            window = rets[s - 47:s + 1]
            mean = math.fsum(window) / 48.0
            var = math.fsum((x - mean) * (x - mean) for x in window) / 48.0
            vol = math.sqrt(var) if var > 0 else 0.0
            path = math.fsum(abs(x) for x in window)
            r48 = lag(48)
            er = abs(r48) / path if path > 0 else None
        r48, r8 = lag(48), lag(8)
        ts = None
        z = None
        if vol:
            ts = (self.ema_fast[asset] / self.ema_slow[asset] - 1.0) / (vol * SQRT24)
            if r48 is not None:
                z = r48 / (vol * SQRT48)
        return {
            "px": close_int / PBTC,
            "r1": rets[s] if s >= 1 else 0.0,
            "r4": lag(4), "r8": r8, "r48": r48,
            "vol": vol, "er": er, "ts": ts, "z": z,
            "up": self.ema_fast[asset] > self.ema_slow[asset],
        }

    def on_line(self, asset, t, o, h, l, c):
        if self.cur_t is None or t != self.cur_t:
            if self.cur_t is not None:
                self.strategy.note_step_equity(self.last_equity / PBTC)
            self.cur_t = t
            self.step += 1
        self._settle(asset, o)
        cf = float(c)
        if self.closes[asset]:
            self.returns[asset].append(math.log(cf / self.closes[asset][-1]))
        else:
            self.returns[asset].append(0.0)
        self.closes[asset].append(cf)
        self.log_closes[asset].append(math.log(cf))
        if self.ema_fast[asset] is None:
            self.ema_fast[asset] = cf
            self.ema_slow[asset] = cf
        else:
            self.ema_fast[asset] += self.k_fast * (cf - self.ema_fast[asset])
            self.ema_slow[asset] += self.k_slow * (cf - self.ema_slow[asset])
        self.latest[asset] = c
        snap = self._snapshot(asset, c)
        self.snaps[asset] = snap
        equity_now = self.equity()
        self.last_equity = equity_now
        invested = sum(
            _marked(self.qty[a], self.latest[a])
            for a in ASSETS if a in self.latest and self.qty[a]
        )
        queued_spend = sum(
            q[1] for q in self.queued.values() if q and q[0] == "buy"
        )
        cash_pct = int((self.cash - queued_spend) * 100 // equity_now) \
            if equity_now > 0 else 0
        port = {
            "step": self.step,
            "E": equity_now / PBTC,
            "cash_pct": cash_pct,
            "invested_frac": invested / equity_now if equity_now > 0 else 0.0,
            "pending_frac": queued_spend / equity_now if equity_now > 0 else 0.0,
            "holding": {a: self.qty[a] > 0 for a in ASSETS},
            "trades": self.trades,
        }
        decision = self.strategy.verdict(asset, snap, self.snaps, port)
        if decision[0] == "buy":
            spend = equity_now * decision[1] // 100
            if spend > self.cash - queued_spend or spend <= 0:
                return ("hold",)
            self.queued[asset] = ("buy", spend, self.step, decision[2])
            return ("buy", decision[1])
        if decision[0] == "sell":
            want = equity_now * decision[1] // 100
            qty = want * PBTC // self.latest[asset]
            held = self.qty[asset]
            if qty >= held:
                qty = held
            if qty <= 0:
                return ("hold",)
            reason = self.strategy.pos[asset].why_out
            self.queued[asset] = ("sell", qty, self.step, reason)
            return ("sell", decision[1])
        return ("hold",)


def _digit_string(value):
    return isinstance(value, str) and value.isdigit() and 0 < len(value) <= 20


def parse_candle(line):
    try:
        obj = json.loads(line)
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    asset = obj.get("asset")
    if asset not in ASSETS:
        return None
    t = obj.get("t")
    if not isinstance(t, int) or isinstance(t, bool):
        return None
    prices = []
    for key in ("open", "high", "low", "close"):
        value = obj.get(key)
        if not _digit_string(value):
            return None
        prices.append(int(value))
    o, h, l, c = prices
    if o <= 0 or c <= 0:
        return None
    return asset, t, o, h, l, c


def main():
    feed = Feed()
    out = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        candle = parse_candle(line)
        if candle is None:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        try:
            action = feed.on_line(*candle)
        except Exception:
            action = ("hold",)
        if action[0] == "hold":
            out.write('{"action":"hold"}\n')
        else:
            out.write(json.dumps({"action": action[0], "pct": int(action[1])},
                                 separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
