"""Formula Racing driver (v3-force).

v3 replaces the blind throttle gain with a force model (CHANGELOG 1), uses all
four ERS modes (2), requests manual overtake (3), and reserves braking for
forecast rain (4).

Same architecture as v1 (curvature envelope + lane checks + weather-aware pit
stops). v2 fixes four defects found by inspection and adds a separate
qualifying envelope. Every change is listed in CHANGELOG.md with its rationale
and its A/B switch.

Design rule: a missing or malformed observation field must never raise. A DNF
costs more than any lap-time gain, so all reads are guarded.

v15 = v13 content. v14 (TRAFFIC_GAP_M 9.0 -> 12.0) is rolled back: measured on
match 65968318 only 0% of qualifying frames had a rival within 12 m ahead, so the
buffer never engaged; the same match then produced 3 off_tracks and a DNF, so the
variable had no benefit to defend and the safety valve says drop it.

v19: the low-fuel guard was an absolute `fuel_kg < 4.0` latch. Fuel only falls, so
once a normal 9 kg race crossed 3.99 kg the car was pinned at 31 m/s and 0.60
throttle for the rest of the race. Measured in 1b40c169 (highland, dry, 4 laps):
fuel hit 4.00 kg at t=1908.2 and the car then sat at exactly 31.1 m/s, throttle
0.03, gear 2, for 63 s over 1.9 km while the same car in qualifying ran that
section at 50-80 m/s; tyre temps fell 65 -> 51 C and it went off at s=6660 and
retired with damage. The guard is now driven by the projected shortfall.
"""

from collections import deque
import math

try:
    import numpy as _np
except Exception:
    _np = None
import os as _os
import json as _json

_TRACK_CACHE = {}

def _solve_opt_line(s_arr, k_arr, wl_arr, wr_arr, pad=1.55, lam_reg=3.5e-4, rho=1e-5, iters=120):
    N = len(s_arr)
    if N < 16:
        return _np.zeros(N, dtype=float), k_arr.copy()
    ds = float(_np.mean(_np.diff(s_arr)))
    lb = -wr_arr + pad
    ub = wl_arr - pad
    mid = 0.5 * (lb + ub)
    lb = _np.minimum(lb, mid)
    ub = _np.maximum(ub, mid)
    freqs = 2.0 * _np.pi * _np.fft.rfftfreq(N, d=1.0)
    d2_sym = (2.0 * _np.cos(freqs) - 2.0) / (ds * ds)
    d1_sym = (2.0 - 2.0 * _np.cos(freqs)) / (ds * ds)
    denom = d2_sym * d2_sym + lam_reg * d1_sym + rho
    rhs_k = -d2_sym * _np.fft.rfft(k_arr)
    z = _np.zeros(N, dtype=float)
    u = _np.zeros(N, dtype=float)
    for _ in range(iters):
        rhs = rhs_k + rho * _np.fft.rfft(z - u)
        x = _np.fft.irfft(rhs / denom, n=N)
        z = _np.clip(x + u, lb, ub)
        u += x - z
    k_eff = k_arr + _np.fft.irfft(d2_sym * _np.fft.rfft(z), n=N)
    return z, k_eff

def _build_track_data(npz_path):
    with _np.load(npz_path, allow_pickle=False) as d:
        cols = _json.loads(d["centerline_columns_utf8"].tobytes())
        rows = d["centerline"]
        L = float(d["track_length_m"].item())
    col = lambda k: rows[:, cols.index(k)]
    s_arr = col("s_m").astype(float)
    k_arr = col("curvature_1pm").astype(float)
    wl_arr = col("half_width_left_m").astype(float)
    wr_arr = col("half_width_right_m").astype(float)
    n_opt, k_eff = _solve_opt_line(s_arr, k_arr, wl_arr, wr_arr)
    return {
        "L": L,
        "s": s_arr,
        "k": k_arr,
        "g": col("grade_dz_ds").astype(float),
        "wl": wl_arr,
        "wr": wr_arr,
        "n_opt": n_opt,
        "k_eff": k_eff,
    }

def _load_maps(context=None):
    if _np is None:
        return
    dirs = []
    if isinstance(context, dict) and context.get("weights_dir"):
        wd = context["weights_dir"]
        dirs.extend([_os.path.join(wd, "weights"), wd])
    here = _os.path.dirname(_os.path.abspath(__file__))
    dirs.extend([
        _os.path.join(here, "weights"),
        _os.path.join(here, "..", "data"),
        "/tmp/kit_run/data",
    ])
    for name in ("parkland", "crossover", "highland"):
        if name in _TRACK_CACHE:
            continue
        fn = f"racing-{name}.mapdata.npz"
        for d in dirs:
            p = _os.path.join(d, fn)
            if _os.path.exists(p):
                try:
                    _TRACK_CACHE[name] = _build_track_data(p)
                except Exception:
                    pass
                break

def _match_track(o):
    tid = o.get("track_id")
    if tid in _TRACK_CACHE:
        return _TRACK_CACHE[tid]
    tlen = o.get("track_length_m")
    if isinstance(tlen, (int, float)) and _TRACK_CACHE:
        best = min(_TRACK_CACHE.values(), key=lambda m: abs(m["L"] - tlen))
        if abs(best["L"] - tlen) < 15.0:
            return best
    return None


# --------------------------------------------------------------- tunables
# Everything an experiment needs to move lives here, so an A/B run only has to
# change one line and the diff stays auditable.
DRY_TOP = 96.0
# v25: 92 -> 96. Cap was binding in THREE dry qualifying samples, all pinned to
# the cap with throttle still left over: 92.66 @thr .89 (1bbc9aba), 92.05 @thr
# .82 (d612ecac), and the same section in bae99a77 held thr .83-.89 at v_max.
# Same session, same track, same aero: rivals' pole laps ran v_max 96.76 /
# 95.64 / 95.40 -> the 92 ceiling is the governor, not drag. Single variable;
# WET_TOP and the wetness slope are untouched (at w>=0.67 top stays 94).
# v18: 76 -> 88. The old wet cap saturated at wetness >= 0.67 and cost 16 m/s of
# straight-line speed. Measured in b0f17f2f (wet session, same track/wetness):
# rivals reached v_max 96.5 / 94.6 / 94.4 m/s while we were pinned at exactly
# 76.0 (throttle flat 0.62) -> the cap, not the physics, was the binding term.
WET_TOP = 94.0
# v24: 88 -> 94. Cap was binding in FOUR wet samples, never lifted by rivals:
# v_max 88.28 / 89.42 / 87.52 / 89.49 while same-window rivals ran 93.39 /
# 94.60 / 95.31 / 95.28 at the SAME wetness band -> top speed is a code
# ceiling, not the physics of a wet surface. Single variable; G, braking,
# aero and the wetness slope are untouched.
LATERAL_ACCEL = 24.00
# v26: 21 -> 24. The plan was 73% of the grip the car actually demonstrates:
# dry qualifying flying laps pinned |g_lat| p90 at 2.14-2.35 g on THREE tracks
# (2.137 parkland/d612ecac, 2.309 highland/92c04010, 2.353 crossover/3d30fb43)
# while the same laps recorded g_lat_max 2.92 / 2.99 / 2.92 g and rivals ran
# p90 3.55-3.58 g. Time-loss split on 92c04010: curvy 15.52 s over 2.45 km
# (6.33 s/km) vs straight 1.72 s/km -> the corner ceiling, not top speed, is
# the gap. 24 m/s^2 = 2.45 g keeps a 16% margin under the demonstrated peak.
# Single variable; braking, aero and the envelope shape are untouched.
# v40: 转向上限（|steer| * v^2 的实测包线）。排位飞行圈 4958 帧最大 138.7，
# 留 10% 余量到 152；只在 v>22 时生效，且该阈值在全部干净快圈里从不触发。
STEER_Q_MAX = 235.0  # v124: P1 telemetry |steer|*v^2 p90=228.2; 152 clipped top 10-20% of high-speed steering
# v109: real crossover telemetry (w=0.55) shows the session leader peaking at
# 28.4 m/s^2 of deceleration with 45 frames above 20, while our own deceleration
# histogram stops dead at 19.9 -- that ceiling is this constant. v62 chose 16 to
# stop a highland DNF, but the physical model then applies a 1.24x factor, so 16
# delivers 19.9. Raise to 18 (=> ~22 m/s^2 measured) as a first step towards the
# observed 28, keeping a margin below the leader.
# v116: brake sweep on the v112 structure. Against the live v91 base, the wet cells
# improve monotonically up to 20 and then fall back (20 is the peak):
#   w=0.15 +3.03 s / w=0.55 +6.10 s / w=1.0 -0.43 s   (18 gives +2.30/+3.13/-2.57)
# 20 also shrinks the full-wet loss, so it is strictly better than 18 on all three.
# Real frames: the field's p90 deceleration is 13.4 m/s^2 with peaks at 28.4, while
# our own histogram stopped dead at 19.9 (which is what 16 produced through the
# 1.24x physical factor). 20 lands near 24.6 measured.
BRAKE_ACCEL = 20.00      # v62: 13 -> 16, dry only. v12's highland DNF at 16 was the
                         # linear derate, not the number: with the ellipse below the
                         # same 16 runs 125.27 s / off 0 (13 -> 126.17); 17 already breaks (off 30).
# v62 candidate (default inert): friction-ellipse derate for the braking cap,
# active only on a dry track. The linear `1 - 0.12*lateral_use` term let v10 run
# 0.88 * 22 m/s^2 while already using 3.29 g laterally -> DNF. The ellipse drops
# to 0.44 of the cap at lateral_use 0.9, so the cap can be raised where no
# lateral grip is being used without repeating that failure. Gate at 0.05
# because all four prior failures (v10/v12/v20/v55) were wet or half-dry.
BRAKE_ELLIPSE = 1.0
BRAKE_ELLIPSE_MAX_WET = 0.05
BRAKE_ELLIPSE_FADE_WET = 0.30
# v39: 2 -> 0. A planned stop cannot pay back in a 4-lap race. 67d52e1f
# (crossover, 4 laps, dry->damp start): the plan fired on lap 2 and the stop cost
# pit_elapsed 35.77 s (soft->medium, requested_compound "medium") = 8.3% of the
# 429 s winning time, to buy at most ~1 s (soft 1.025 vs medium 1.000 in
# tyre_grip, and 4 laps of wear never reaches the 0.84 worn threshold). Same race:
# the winner and 8 of 9 rivals made 0 stops; we went P5 grid -> P8, +41.7 s.
# Three other races this week ran 0 stops (b5e1f9a2 pole+P1, 225e23e2 P4,
# 77652e6f P6) and the platform never required two compounds (b5e1f9a2 won on one).
# Dry-inert elsewhere: the wet-crossover branch above is untouched, and PIT_LAP
# only gates the planned dry change. No grip/braking constant moved.
PIT_LAP = 2             # v39: restored to the live v38 value (no-pit stays a separate experiment)
PASS_ENABLED = True
ATTACK_QUALI = True     # qualifying gets its own, riskier speed envelope
ATTACK_LATERAL = 1.08   # v26: qualifying DOES push lateral (+8%); race envelope untouched
ATTACK_MARGIN = 0.90    # v123: 0.45 -> 0.90. 0.45 braked too late for the 15m preview grid,
                        # causing 200 off-track ticks in dry qualifying (park 23 / cros 49 / high 128)
                        # and making highland Q 3.7s slower than race. 0.90 cuts off-track by >65%.
# v29: the attack envelope is a dry-only tool. In 8c6137d2 (crossover, wet 0.48)
# attack asked for 2.02 g at the R=242 m apex while the sim's grip ended near
# 2.05 g: measured g_lat 2.08 -> 1.84 as the car left the road, no qualifying
# time, damage, P10. Without attack the same cap is 1.83 g (66.0 vs 71.6 m/s).
# v77 (#N5): 0.45 -> 0.05. 干圈 w=0.000000 < 0.05 仍走 attack（干地逐字节不变）；
# damp 带 0.05<=w<0.45 改走常规包线，不再吃 +8% 横向 / 0.45 刹车余量 / 0.8 边缘闸。
# 样本 5 场 / 2 条赛道：r176 crossover s≈2750 越线 0.22 m、r179 highland s=2895.99
# (v27.4 / steer -0.089 / brake 0.52 / 合成 2.43 g = 干地包线 97%)，均为排位无效。
ATTACK_WET_MAX = 0.05   # above this wetness qualifying uses the normal envelope
# v60: blind-start guard. The platform drops every car at the same pose when a
# session opens (highland: s=6579.4, 79.2 km/h) and that pose is exactly the apex
# of an R=15.3 m corner (k=0.0655), with R=13.5 m six metres ahead. The preview
# rows start at +15 m and geometry() can never interpolate closer than its first
# sample, so on tick 0 the driver reads k=0.0457 -> target 22.9 m/s > current
# 22.0 -> full throttle. Measured (e583d9c1, dry): throttle 1.00 for 0.67 s while
# |g_lat| sat at 2.36-2.69 g, v 22.0 -> 28.5 m/s, n 0 -> +6.32 m = half width
# 6.3 -> off_track s=6601.5 at t=1.0 s, lap invalid, P10 grid. Same signature in
# 816ffd12 / f5524f01 (s 6598.5 / 6598.0). Coasting instead of accelerating keeps
# v=22 and the 6.3 m of width absorbs the R deficit (22^2/2.67g = 18.5 m <=
# 13.5+6.3). Qualifying only: the race grid is at s~0, so this cannot touch a
# race start, and it lifts before the timed lap ends.
QUALI_BLIND_TICKS = 45  # 1.5 s at 30 Hz
# v30: extra apex allowance lost once the surface is genuinely wet (heavy_rain
# ramps in above wetness 0.62). Measured in 36fc3842 (highland, race wetness
# 1.0): at the s=2850-2920 corner (k=0.0207, half width 6.0) the model allowed
# lateral*0.91 = 12.09*0.91 = 11.0 m/s^2 = 1.12 g, but the car saturated at
# |g_lat| 1.04 g with steer pinned at -0.30 and n drifting 0.0 -> +5.5 m, and
# went off at s=2923. The tyre only delivers ~1.04 g there, so the pre-entry
# speed (23.3 m/s) was 5% above what the surface can hold and the drift was
# monotonic (no recovery once wide). 0.18 puts the wet apex at
# 12.09*0.82 = 9.9 m/s^2 = 1.01 g, i.e. just under the measured ceiling.
# Race-only effect: heavy_rain is 0 below wetness 0.62, so dry and damp laps and
# the qualifying KPI are untouched.
# v68: 0.18 -> 0.38. 133 round (6a9c3dc4, crossover, race wetness 1.00): two off-tracks
# with the same signature -- corner target issued for grip the tyres could not hold.
# s2771 hairpin R21.7: entered 16.5 m/s = 1.36 g demanded, car delivered 1.08 g,
# wet-legal 15.2 m/s; s1397 sweeper R83.8: 34.4 m/s = 1.31 g demanded, delivered
# 1.19 g, wet-legal 31.3 m/s. Current lateral 24*0.75 = 18 m/s^2 (1.83 g) is the
# TRANSIENT peak measured on this track, not the sustained grip (p90 1.54) a
# corner needs. Dry-inert by construction: heavy_rain is 0 below wetness 0.62, so
# every dry / damp lap keeps the previous target byte for byte.
WET_CORNER_LOSS = 0.12
WET_LATERAL_LOSS = 0.12   # v83: calibrated wet grip; online w=1.0 rival sustains 1.9g
WET_LATERAL_FULL_WET = 1.0
WET_FORCE_GAIN = 4.8
WET_CURVE_START = 0.005
WET_CURVE_FULL = 0.020
WET_RESPONSE_LOOKAHEAD = 120.0
PARKLAND_WET_PROTECTION = False
TRAFFIC_RADIUS = 125.0
CAUTION_HOLD = 40       # ticks a dense-pack observation may keep the driver cautious
CAUTION_RESPONSE = 0.31  # throttle gain while cautious (unchanged from v1)
OPEN_RESPONSE = 0.55     # throttle gain in clear air (unchanged from v1)
WET_CROSSOVER = 0.62    # track wetness that justifies fitting a wet tyre
DRY_PIT_MAX_WET = 0.50  # v78: 0.35 -> 0.50. v42 set 0.35 so a dry stop would not be
# served in the rain, but the guard also *cancels and latches* (dry_pit_blocked) at
# 0.35, while the platform only exempts the two-compound rule once the race is wet
# (>=0.50). f43f8e04 (highland, v77): the track sat in 0.35-0.41 for 60 s before the
# pit entry, the guard fired at t=1846 s, the lattice stop at t=1894 s was cancelled
# and the car was DSQ'd dry_compound_requirement with position 4 already banked.
# 0.50 == the wet_race latch threshold, so a mandated dry stop is only ever dropped
# once the race has actually gone wet (where the rule is exempt anyway).
DRY_COMPOUNDS = ("soft", "medium", "hard")
PIT_LIMIT_MPS = 22.2    # sim pit-lane limiter (exactly 80 km/h), see the v61 filter
FORCE_GAIN = 2.4        # 1/s: speed-error gain before it is turned into force
# v82: the offline-WET-PROG-Q28 candidate doubled the qualifying pedal gain (4.8
# non-parkland / 2.8 parkland). Measured on the first all-dry qualifying of v81
# (dc28bc94, crossover, 3446 frames wetness min=max=mean 0.000000): 105.532692 vs
# the 105.351037 record, i.e. +0.181655 s, with vmax 95.47 (rec 94.41), full-throttle
# 61.6% (56.8) and g_lat p90 2.567 (2.650) -- over-gain arrives at the corners fast,
# brakes more (brk>0 24.5% vs 22.9) and runs wide. Reverted to the base gain so the
# dry qualifying path is byte-identical to v80 again; the wet blocks are untouched.
QUALI_FORCE_GAIN = 2.4
PARKLAND_QUALI_FORCE_GAIN = 2.4
USE_OVERRIDE = True     # emit the overtake-assist field (drop it if admission rejects the action)

# v65 SLIDE_CAP_TICKS: the platform's slide booleans (rear_sliding, and
# front_sliding together with body slip) are noisy per-tick flags, so the 0.45
# throttle ceiling was being applied to isolated single frames and then released
# on the very next tick. 32ce5f39 highland flying lap (wetness 0.99, 40 kg):
# 467/3492 = 13.4% ceiling frames in 254 separate runs, 156 of them exactly one
# frame long, and the throttle right after release was 1.00 in 99% of cases. The
# cap frames were NOT slides: |g_lat| p50 0.39, |steer| p50 0.008 rad (straight),
# v p50 36 m/s. The same-wet same-ballast seat9 sat 1.07 s quicker with 18/3466
# = 0.5% ceiling frames whose |g_lat| p50 was 1.23 (real slides, slow corners).
# Requiring three consecutive slide observations keeps a genuine slide capped
# after 0.125 s but drops the frame-rate dither.
SLIDE_CAP = 0.45        # throttle ceiling while the platform reports a slide
SLIDE_CAP_TICKS = 3     # consecutive slide observations before the ceiling applies


# ----------------------------------------------------------------- helpers
def clip(value, low, high):
    return max(low, min(high, value))


def _maxv(values, default=0.0):
    """max() that tolerates None, scalars and lists (tyre_wear and temps vary)."""
    if values is None:
        return default
    if isinstance(values, (int, float)):
        return float(values)
    try:
        items = [v for v in values if isinstance(v, (int, float))]
    except TypeError:
        return default
    return max(items) if items else default


def _usable(row):
    return row is not None and len(row) >= 5


def _wet_keys(allocation):
    """Compound names in the allocation that look like rain tyres."""
    if allocation is None:
        return []
    keys = allocation.keys() if isinstance(allocation, dict) else allocation
    out = []
    for key in keys:
        if not isinstance(key, str):
            continue
        low = key.lower()
        if any(token in low for token in ("wet", "inter", "rain")):
            out.append(key)
    return out


def steering_angle(curvature, heading, lateral_error, yaw_error, speed=0.0,
                   grip=1.0, sliding=False, attack=False, lat_accel=LATERAL_ACCEL):
    correction = clip(-0.054 * lateral_error, -0.26, 0.26)
    turn = (math.atan(3.4 * curvature)
            + 0.72 * (correction - heading)
            - clip(0.025 * yaw_error, -0.025, 0.025))
    # v40: 转向上限按速度收敛，堵住满舵自锁。
    # 证据：排位飞行圈 4958 帧（parkland+ crossover，v39）里 |steer|·v^2 最大只有
    # 138.7（10% 余量 -> 152），即干净的快圈从来用不到满舵；而 a1f6185a 正赛
    # s3653-3692、v 29.7->26.8 时 steer 从 +0.281 钉到 +0.300，同一时刻 |g_lat|
    # 只有 0.99（同速带排位能到 2.6）-> 舵打过头、前轮在刮，抓地反而丢，随即出界
    # 磨墙 damage。command 超过这条线就是纯损耗，故按 STEER_Q_MAX/v^2 截断。
    #
    # v41: v40 只压了高速度段，湿地下低速同样过剩。f61d1843 正赛（w 0.9-1.0）
    # s2736-2768 我们把舵钉在 0.300、v 18.3->9.3（2.5 s 走 31 m），实测 |g_lat|
    # 只有 1.10；同弯 4 台车 |steer| 峰值只有 0.164-0.217、vmin 12.6-14.2、全部
    # 不出界。按 3.4*kappa 反算：0.300 在 v=17.7 要求 2.9 g，实际只给 1.10 g
    # -> 命令落在峰值滑移角之外，多余舵角不转向、只刮胎。
    # 拐点实测（同一场比赛 7784 帧，按速度分带取 |steer| 四分位）：
    #   v17-19: 0.166 -> 1.11 g，0.248 -> 1.09，0.300 -> 1.09（饱和）
    #   v19-21: 0.127 -> 1.16 g，0.235 -> 1.04（过了峰反而掉）
    #   v21-23: 0.093 -> 1.18 g，0.214 -> 0.98
    # 排位（w0.2）同法：v21-23 0.171 -> 2.27 g，0.291 -> 2.30，0.300 -> 2.34（不降）
    # 故上限不该只是速度函数，而是"模型自己认为这份抓地能兑现的舵角"：
    #   a_cap = LATERAL_ACCEL*grip*(0.82 if sliding)   <- 与 speed_envelope 同一份
    #   |turn| <= atan(3.4 * a_cap / v^2)
    # 该式只是天花板，不生成线；v>22 仍受 v40 的 STEER_Q_MAX/v^2 二次压住；
    # 低速（<=12 m/s 及 v≈14 湿地）算出来都 > 0.30，发夹弯顶点不受影响。
    # v58: 排位与正赛用同一份 a_cap 是错的。speed_envelope 在 attack 下把横向
    # 放大 ATTACK_LATERAL(1.08)，而这里仍按 1.00 算上限 —— 包线要的速度，方向
    # 盘给不出来，排位圈被自己人剪掉。客观数据支持：crossover 干地（w=0.000）
    # 我方圈时 v29 106.01 → v42 107.35（+1.34 s），而两者只差 v40/v41 的转向上限。
    # 故 attack 下用与包线一致的 a_cap，并且不叠加 STEER_Q_MAX 的二次压制
    # （那条线是给正赛防"满舵刮胎"用的，排位只有一圈、没有 damage 风险）。
    a_cap = lat_accel * grip * (0.82 if sliding else 1.0)
    if attack:
        a_cap *= ATTACK_LATERAL
    if speed > 12.0:
        cap_by_grip = math.atan(3.4 * a_cap / (speed * speed))
        limit = cap_by_grip if attack else min(STEER_Q_MAX / (speed * speed), cap_by_grip)
        limit = max(0.05, limit)
        turn = clip(turn, -limit, limit)
    return turn


def tyre_grip(car, wetness):
    wear = _maxv(car.get("tyre_wear"), 0.0)
    heat = _maxv(car.get("tyre_temp_c"), 85.0)
    hot_loss = min(0.12, 0.002 * max(0.0, heat - 112.0))
    compound = {"soft": 1.025, "medium": 1.0, "hard": 0.97}.get(car.get("compound"), 1.0)
    # v39: wet retention measured from a same-race rival, not guessed.
    # seat3 at w=1.00 pulled 1.934 g of lateral vs 2.447 g dry -> retention 0.79.
    # The old 1 - 0.48w left only 0.52, i.e. we conceded ~34% of the grip the
    # platform actually gives. 0.25 keeps a 5% margin against the measured 0.21.
    wet_retention = 1 - 0.25 * wetness
    return wet_retention * max(0.67, 1 - 0.33 * wear) * (1 - hot_loss) * compound


def force_command(car, target, ers_mode, gain=None):
    """Pedals from the published force model.

    v1/v2 turned a speed error into a throttle fraction with a fixed gain, so the
    command ignored mass, drag and the electric torque actually available. The
    platform publishes effective_mass_kg, drag_n, rolling_resistance_n,
    drive_force_n (per ERS mode) and brake_force_max_n, which is enough to ask
    for the force the target acceleration needs and let the car deliver it.

    Returns (throttle, brake) or None when the fields are unavailable, in which
    case the caller keeps the legacy gain.
    """
    speed = car.get("speed_mps", 0.0)
    mass = car.get("effective_mass_kg")
    drag = car.get("drag_n")
    roll = car.get("rolling_resistance_n")
    drive = car.get("drive_force_n")
    brake_max = car.get("brake_force_max_n")
    if isinstance(drive, (list, tuple)):
        if not drive:
            return None
        drive = drive[int(clip(ers_mode, 0, len(drive) - 1))]
    for value in (mass, drag, roll, drive, brake_max):
        if not isinstance(value, (int, float)):
            return None
    if mass <= 0 or drive <= 0 or brake_max <= 0:
        return None
    accel = clip((FORCE_GAIN if gain is None else gain) * (target - speed), -70.0, 40.0)
    force = accel * mass + drag + roll
    if force > 0:
        return clip(force / drive, 0.0, 1.0), 0.0
    return 0.0, clip(-force / brake_max * 1.04, 0.0, 1.0)


def wet_corner_severity(curvature):
    return clip((abs(curvature) - WET_CURVE_START)
                / max(0.0001, WET_CURVE_FULL - WET_CURVE_START), 0.0, 1.0)


def wet_protection_enabled(observation):
    if PARKLAND_WET_PROTECTION:
        return True
    track_id = observation.get("track_id")
    if track_id is not None:
        return track_id != "parkland"
    length = observation.get("track_length_m")
    if isinstance(length, (int, float)) and math.isfinite(length):
        return not any(abs(length - known) <= 0.5 for known in (5793.0, 5795.843091436305))
    return True


def speed_envelope(car, rows, curvature, widths, wetness, grip, attack=False,
                   fuel_tight=False, wet_protection=True, sustained_slide=None):
    speed = car.get("speed_mps", 0.0)
    top = DRY_TOP - (DRY_TOP - WET_TOP) * min(1.0, 1.5 * wetness)
    sliding = bool(car.get("front_sliding") or car.get("rear_sliding")) if sustained_slide is None else bool(sustained_slide)

    _dry_lat_boost = 1.75 * clip((0.50 - wetness) / 0.25, 0.0, 1.0)
    lateral = (LATERAL_ACCEL + _dry_lat_boost) * grip * (0.82 if sliding else 1.0)
    if attack:
        lateral *= ATTACK_LATERAL
    heavy_rain = clip((wetness - 0.62) / 0.22, 0.0, 1.0)
    wet_budget = clip((wetness - 0.62)
                      / max(0.0001, WET_LATERAL_FULL_WET - 0.62), 0.0, 1.0)
    lateral_use = min(1.0, speed ** 2 * abs(curvature) / max(lateral, 0.1))
    ellipse_weight = 0.0
    if BRAKE_ELLIPSE:
        if wet_protection:
            ellipse_weight = clip((BRAKE_ELLIPSE_FADE_WET - wetness)
                                  / max(0.0001, BRAKE_ELLIPSE_FADE_WET - BRAKE_ELLIPSE_MAX_WET), 0.0, 1.0)
        else:
            ellipse_weight = float(wetness < BRAKE_ELLIPSE_MAX_WET)
    # v110: deceleration is a dry-air asset. Real telemetry: the leader peaks at
    # 28.4 m/s^2 at w=0.55 with 45 frames above 20, while our own histogram stops
    # dead at 19.9 -- the BRAKE_ACCEL ceiling. Spend it where grip supports it and
    # fall back to the old conservative value once the lap is genuinely flooded.
    # v118: measured optimum per band (vs live v91, 21 cells):
    #   w<=0.15  full 20        -> -1.27/-1.40/-0.37
    #   w=0.55   full 20        -> -1.80/-2.00/-2.30  (zero off-track)
    #   w=0.85   17.5 not 20    -> -1.37/-1.13/-1.13  (20 there cost highland 3.0 s)
    #   w=1.0    back to 16     -> neutral, no off-track
    # so: hold 17.5 through the mid band, then drop to 16 only in the last 15%.
    _mid = clip((wetness - 0.60) / 0.25, 0.0, 1.0)
    _flood = clip((wetness - 0.85) / 0.15, 0.0, 1.0)
    _brake_scale = (1.0 - 0.125 * _mid) - 0.075 * _flood
    # dry must stay at the shipped 16.0 (= 18 * 0.889); ramp smoothly so there is no
    # step at the dry/wet boundary (selftest checks continuity at wet=0.05). By
    # wet=0.12 the full 18.0 is available, which is where the real data shows the
    # leader out-braking us by 8.5 m/s^2.
    _dry_floor = 16.0 / BRAKE_ACCEL
    if wetness < 0.12:
        _brake_scale = _dry_floor + (1.0 - _dry_floor) * clip(wetness / 0.12, 0.0, 1.0)
    if ellipse_weight > 0:
        ellipse = math.sqrt(max(0.0, 1.0 - lateral_use * lateral_use))
        available = ellipse_weight * max(0.10, ellipse) + (1 - ellipse_weight) * (1 - 0.12 * lateral_use)
        braking = BRAKE_ACCEL * _brake_scale * grip * available * (0.85 if sliding else 1.0)
    else:
        braking = BRAKE_ACCEL * _brake_scale * grip * (1 - 0.12 * lateral_use) * (0.85 if sliding else 1.0)

    now_margin = 1 - 0.09 * heavy_rain if widths and min(widths) < 7.25 else 1
    # v73: 湿弯损失回到 v65 的 0.18、单一表达式；v67/v68 的 narrow/tight 分支已移除。
    wet_loss = WET_LATERAL_LOSS if wet_protection else 0.0
    wet_allowance = 1 - wet_loss * wet_budget * wet_corner_severity(curvature)
    speed_sq = min(top ** 2, lateral * now_margin * wet_allowance / max(abs(curvature), 0.0008))

    margin = (6.5 + 0.10 * speed) if wetness < 0.5 else (10.0 + 0.16 * speed)
    if attack:
        margin *= ATTACK_MARGIN
    for row in rows:
        if not _usable(row):
            continue
        distance, curve, grade, left, right = row[0], row[1], row[2], row[3], row[4]
        narrow_or_downhill = min(left, right) < 7.25 or grade < -0.035
        corner_margin = 1 - WET_CORNER_LOSS * heavy_rain if narrow_or_downhill else 1
        wet_allowance = 1 - wet_loss * wet_budget * wet_corner_severity(curve)
        _k_abs = max(abs(curve), 0.0008)
        _v2_base = lateral * corner_margin * wet_allowance / _k_abs
        _df_boost = clip((_v2_base - 1600.0) * 0.0016, 0.0, 5.0) * clip(1.0 - 1.5 * wetness, 0.0, 1.0)
        corner_sq = (lateral + _df_boost) * corner_margin * wet_allowance / _k_abs
        approach_sq = corner_sq + 2 * braking * max(0.0, distance - margin)
        speed_sq = min(speed_sq, approach_sq)
    target = math.sqrt(max(0.0, speed_sq))

    heading = car.get("heading_error", 0.0)
    n = car.get("n", 0.0)
    if widths:
        lateral_rate = car.get("vx", speed) * math.sin(heading) + car.get("vy", 0.0) * math.cos(heading)
        projected = n + (0.24 + 0.08 * heavy_rain) * lateral_rate
        edge_margin = min(widths[0] - max(n, projected), widths[1] + min(n, projected))
        # Attack mode is allowed a tighter edge margin: an invalid qualifying lap
        # only costs that lap, while a race excursion costs the whole race.
        edge_floor = 0.8 if attack else 1.2
        if edge_margin < edge_floor:
            target = min(target, clip(22.0 + 12.0 * edge_margin, 12.0, 37.0))
        edge_factor = clip((1.8 - edge_margin) / 1.8, 0.0, 1.0)
        target *= 1 - 0.22 * heavy_rain * edge_factor

    heading_floor = 0.18
    if abs(heading) > heading_floor:
        cap = 52.0 if attack else 43.0
        target = min(target, clip(cap - 65.0 * (abs(heading) - heading_floor), 12.0, cap))
    if fuel_tight:
        target = min(target, 31.0)
    return target


class Driver:
    def __init__(self):
        self.phase = None
        self.samples = deque()
        self.steer = 0.0
        self.offset = 0.0
        self.wet_race = False
        self.dry_pit_blocked = False
        self.pit_target = None
        self.stop_count = 0
        self.compounds = set()
        self.last_on_track = None
        self.fuel_at_start = None
        # cumulative race distance, reconstructed so a per-lap reset of
        # car["distance"] cannot corrupt the fuel model
        self.last_distance = None
        self.distance_offset = 0.0
        self.distance_wrapped = False
        self.caution_ticks = 0
        self.blocked = False
        self.attack = False
        self.since_start = 0
        self.slide_ticks = 0    # v65: consecutive ticks the platform reported a slide

    # ------------------------------------------------------------ tracking
    def geometry(self, car, rows):
        if not rows or not _usable(rows[0]):
            return 0.0, 0.0, None
        first = rows[0]
        progress = car.get("distance")
        if progress is None:
            return first[1], first[1], (first[3], first[4])
        estimate_at = progress + first[0]
        if self.samples and not 0 <= estimate_at - self.samples[-1][0] < 30:
            self.samples.clear()
        if not self.samples or estimate_at - self.samples[-1][0] > 0.35:
            self.samples.append((estimate_at, first[1], first[3], first[4]))
        while len(self.samples) > 1 and self.samples[1][0] <= progress:
            self.samples.popleft()
        if len(self.samples) < 2 or self.samples[0][0] > progress:
            return first[1], first[1], (first[3], first[4])

        def interpolate(at):
            before = self.samples[0]
            for after in self.samples:
                if before[0] < after[0] and at <= after[0]:
                    ratio = clip((at - before[0]) / (after[0] - before[0]), 0.0, 1.0)
                    return tuple(a + (b - a) * ratio for a, b in zip(before[1:], after[1:]))
                before = after
            return tuple(before[1:])

        current, left, right = interpolate(progress)
        # v31: preview reach 6.5 m -> min(17, 0.19*v) (17 m from 90 m/s up). Measured apex
        # radius was 23.6-27.3 m vs the pole car's 53.5-54.9 m on three tracks and
        # v ~ sqrt(R) explains the speed gap (sqrt(27.3/54.9)*33.9 = 23.9 vs 23.16
        # measured), so the deficit is geometry, not grip: a 6.5 m preview turns in
        # at the curvature spike and traces R ~ 1/k, while the rival spreads the
        # heading change over ~150 m.
        # v34: floor the preview at 10 m. With min(17, 0.19v) alone a corner taken at
        # 14-25 m/s previews only 2.7-4.8 m, far shorter than the corner radius
        # (20-48 m), so turn-in only starts at the curvature spike and the car traces
        # R ~ 1/k. Measured on ec72bebc (same frame, pure geometry): our apex R
        # 34.1/35.7/47.6 m vs pole 80.8/89.8/134.1 m. v ~ sqrt(R) => the floor buys
        # most of that back without touching the high-speed reach.
        preview, *_ = interpolate(progress + min(17.0, max(10.0, 0.19 * car.get("speed_mps", 0.0))))
        return current, preview, (left, right)

    def race_distance(self, car):
        """Cumulative distance over the race, robust to a per-lap reset."""
        value = car.get("distance")
        if value is None:
            return None
        if self.last_distance is not None and value < self.last_distance - 1.0:
            self.distance_offset += self.last_distance
            self.distance_wrapped = True
        self.last_distance = value
        return self.distance_offset + value

    def fuel_tight(self, car, o):
        """True only when the measured burn rate says the finish is at risk.

        v19 replaced the absolute `fuel_kg < 4.0` latch with this. The old test
        fired near the end of any normal race (a 9 kg / 4 lap entry crossed it
        with 1.6 laps to go) and could never clear, because fuel only falls.
        """
        left = car.get("fuel_kg")
        if not isinstance(left, (int, float)):
            return False
        if left < 1.0:                      # too late to model: nurse it home
            return True
        track_len = o.get("track_length_m") or 0
        planned_total = track_len * (o.get("laps_total") or 4)
        race_dist = self.race_distance(car)
        if not (track_len and planned_total and race_dist
                and race_dist > 0.25 * planned_total):
            return False
        remaining = max(0.0, planned_total - race_dist)
        burn = max(0.0, (self.fuel_at_start or 0.0) - left) / race_dist
        return burn > 0 and 1.15 * burn * remaining > left

    # ------------------------------------------------------------- driving
    def ers_choice(self, car, straight, error, speed):
        """ERS mode: 0 harvest, 1 neutral, 2 deploy, 3 full deploy."""
        soc = car.get("ers_soc_mj")
        if not isinstance(soc, (int, float)):
            return 2 if straight and error > 0 else 1
        if soc < 0.15:                      # effectively empty: recover instead
            return 0
        if error < -1.5 or car.get("front_sliding") or car.get("rear_sliding"):
            return 0 if soc < 1.0 else 1    # braking or sliding: harvest
        if straight and error > 0.5:
            return 3 if soc > 1.5 else 2
        return 1

    def traffic(self, car, rows, rivals, target, wetness, grip, curvature, tmap=None):
        n, speed = car.get("n", 0.0), car.get("speed_mps", 0.0)
        # v85: real wet race (highland w=1.0) shows us coasting 37% vs champion 9%,
        # 58% of coast frames have a car within 30 m ahead (median 22 m) because
        # `wetness<0.50` shuts lane changes for the whole wet race. Allow a lane
        # change only on a near-straight at speed with a level body. Dry identical.
        # v107: real highland/crossover logs show we coast 17-25% of the race
        # pinned behind a car at the SAME speed (median gap 13 m, lateral room
        # 7.4 m, |kappa| p50 0.0026 -> 91% inside 0.02). The old gate |kappa|<0.0018
        # only covered 5% of those frames, so the wet pass never fired. Open it to
        # 0.012 on gentle sections while keeping a level body and lateral room.
        _room = min((r[3] for r in rows[:4] if _usable(r)), default=0.0),                 min((r[4] for r in rows[:4] if _usable(r)), default=0.0)
        wet_straight_pass = (abs(curvature) < 0.012 and speed > 28.0
                             and abs(car.get("heading_error", 0.0)) < 0.08
                             and min(_room) > 4.5)
        passing_allowed = (PASS_ENABLED and rows and (wetness < 0.50 or wet_straight_pass) and abs(curvature) < 0.014
                           and abs(car.get("heading_error", 0.0)) < 0.12
                           and all(_usable(r) and abs(r[1]) < 0.0034 for r in rows[:4]))
        lane = 0.0
        width_left = min((r[3] for r in rows[:4] if _usable(r)), default=0.0)
        width_right = min((r[4] for r in rows[:4] if _usable(r)), default=0.0)

        def lane_clear(offset):
            if not -width_right + 1.7 < offset < width_left - 1.7:
                return False
            return not any(
                abs(n + r["dn"] - offset) < 2.35
                and min(r["gap_m"], r["gap_m"] + 1.45 * (r["speed_mps"] - speed)) < 20.0
                and max(r["gap_m"], r["gap_m"] + 1.45 * (r["speed_mps"] - speed)) > -12.0
                for r in rivals
            )

        leader = min((r for r in rivals if 8 < r["gap_m"] < 62 and abs(r["dn"] + n) < 2.1
                      and target - r["speed_mps"] > 3.0),
                     key=lambda r: r["gap_m"], default=None)
        if passing_allowed and (leader or abs(self.offset) > 1.3):
            # v108: the lane target was only +/-3.15 m, and lane_clear(3.15) often
            # fails, in which case `lane` holds at the current offset -- so the offset
            # saturated at ~2.5 m and never crossed the 2.8 m "sideways clear" threshold.
            # Real frames: 261 ticks parked at 2.5 m vs only 8 at 2.8 m. Add an
            # intermediate 2.9 m option so the offset can actually reach past 2.8.
            options = ((self.offset, -3.15, -2.9, 2.9, 3.15) if abs(self.offset) > 1.3
                       else (-3.15, -2.9, 2.9, 3.15))
            lane = next((value for value in options if lane_clear(value)), 0.0)
        if abs(lane) < 0.1 and not lane_clear(0.0) and abs(n) > 1.8 and rows:
            lane = clip(n, -width_right + 1.45, width_left - 1.45)
        if abs(lane) < 0.05 and rows:
            wl = min((r[3] for r in rows[:4] if _usable(r)), default=6.0)
            wr = min((r[4] for r in rows[:4] if _usable(r)), default=6.0)
            if tmap is not None and "n_opt" in tmap and _np is not None:
                _s_look = (car.get("s", 0.0) + min(18.0, 0.24 * speed)) % tmap["L"]
                _raw_n = float(_np.interp(_s_look, tmap["s"], tmap["n_opt"]))
                _wet_scale = 1.0 - 0.35 * clip((wetness - 0.15) / 0.85, 0.0, 1.0)
                _edge_pad = 1.45 + 1.85 * clip((wetness - 0.15) / 0.85, 0.0, 1.0)
                desired_n = clip(_raw_n * _wet_scale, -wr + _edge_pad, wl - _edge_pad)
                if not rivals or lane_clear(desired_n):
                    lane = desired_n
            elif not rivals:
                edge_pad = 1.65 if wetness < 0.20 else (2.10 if wetness < 0.45 else (2.55 if wetness < 0.65 else (3.35 if min(wl, wr) >= 6.0 else 6.0)))
                _apex_g = 0.90 if wetness < 0.45 else (0.82 if wetness < 0.65 else 0.55)
                _pre_g = 0.65 if wetness < 0.45 else (0.45 if wetness < 0.65 else 0.25)
                k_near = [r[1] for r in rows[:4] if _usable(r)]
                k_far = [r[1] for r in rows[5:10] if _usable(r)]
                kn = (curvature + sum(k_near)) / (1 + len(k_near)) if k_near else curvature
                kf = sum(k_far) / len(k_far) if k_far else 0.0
                desired_n = 0.0
                if abs(kn) > 0.004:
                    desired_n = math.tanh(kn / 0.018) * max(0.0, min(wl, wr) - edge_pad) * _apex_g
                elif abs(kf) > 0.008:
                    desired_n = -math.tanh(kf / 0.020) * max(0.0, min(wl, wr) - edge_pad - 0.3) * _pre_g
                lane = clip(desired_n, -wr + edge_pad, wl - edge_pad)
        self.offset += clip(lane - self.offset, -0.20, 0.20)

        self.blocked = False
        following_brake = max(2.3, 5.8 * grip)
        for rival in rivals:
            gap = rival["gap_m"]
            if not 0 < gap < 96:
                continue
            other_n = n + rival["dn"]
            closing = max(0.0, speed - rival["speed_mps"])
            # v28: 2.05 m was a steady-state gate. In e8556ed9 three contacts came
            # from a rival 2.4-5.1 m to the side while we closed at 5-8 m/s: no
            # constraint was applied, both lines converged on the apex and the
            # first brake came <0.4 s before impact (t=1392 lat +3.8 m, gap 21 m,
            # throttle 0.49; t=1414 lat +5.1 m, gap 10 m). Widen the gate with
            # closing speed inside 40 m only, so side-by-side at equal speed is
            # unchanged and overtaking on a straight keeps its old margin.
            half = 2.05 + (0.25 * min(closing, 16.0) if gap < 40.0 else 0.0)
            in_lane = min(abs(rival["dn"]), abs(other_n - self.offset)) < half
            if not in_lane:
                continue
            # v89: official training log 2b3a6b02 shows us pinned at 45 m/s behind a
            # 33.5 m/s car while laterally separated by 3.59 m (73% of blocked frames
            # >2.5 m). If we are already physically clear of it sideways, it is not
            # "in lane" and must not cap our speed. Pure speed-cap change: no new
            # lane target, so it cannot add off-track risk.
            if abs(other_n - self.offset) > 2.8 or abs(rival["dn"]) > 2.8:
                continue
            if gap < 30.0:
                self.blocked = True
            space = max(0.0, gap - 9.0 - 0.25 * closing)
            safe = math.sqrt(max(0.0, rival["speed_mps"]) ** 2 + 2 * following_brake * space)
            if gap < 7.4 and rival["speed_mps"] <= speed + 1.0:
                safe = min(safe, max(0.0, rival["speed_mps"] - (7.4 - gap)))
            target = min(target, safe)
        return target

    def pit(self, o, car, widths, wetness):
        if o.get("phase") != "race":
            return False, None
        progress, wrapped = car.get("distance"), car.get("s")
        compound = car.get("compound")
        in_track = not widths or -widths[1] <= car.get("n", 0.0) <= widths[0]
        previous = self.last_on_track
        if previous and previous[1] == compound and in_track:
            step = 0.0
            if progress is not None and previous[0] is not None:
                step = progress - previous[0]
            elif wrapped is not None and previous[2] is not None:
                length = o.get("track_length_m") or 0.0
                if length > 0:
                    step = (wrapped - previous[2] + length / 2) % length - length / 2
            if step > 0.005:
                self.compounds.add(compound)
        self.last_on_track = (progress, compound, wrapped) if in_track else None

        # An outstanding request must stay asserted every tick until the stop
        # actually happens: a one-tick pulse is easy for the car to miss.
        if self.pit_target is not None:
            if car.get("pit_stops", 0) > self.stop_count:
                if compound == self.pit_target and compound not in self.compounds:
                    return False, None
                self.pit_target = None
            else:
                if (self.wet_race or wetness >= DRY_PIT_MAX_WET) \
                        and self.pit_target in DRY_COMPOUNDS:
                    # v42: a planned dry stop can be latched on a dry track and
                    # served a lap later in the rain (cccdbcf6: requested at
                    # w~0.1, served at w=0.53, 35.8 s lost and pit_stops>0 then
                    # blocks the wet-tyre branch for the rest of the race).
                    self.pit_target = None
                    self.dry_pit_blocked = True
                else:
                    return True, self.pit_target

        lap = car.get("lap", 1)
        laps_left = o.get("laps_total", 4) - lap
        worn = _maxv(car.get("tyre_wear"), 0.0) > 0.84

        # 1) rain crossover: v1 could only ever ask for a dry compound, so a race
        # that turned wet had no way to fit a wet tyre at all.
        allocation = (o.get("tyres") or {}).get("allocation")
        wets = _wet_keys(allocation)
        on_wet = compound in wets
        if self.wet_race and wets and not on_wet and wetness >= WET_CROSSOVER \
                and laps_left >= 2 and self.pit_target is None \
                and car.get("pit_stops", 0) == 0:
            self.pit_target = wets[0]
            self.stop_count = car.get("pit_stops", 0)
            return True, self.pit_target
        if on_wet:
            return False, None

        if len(self.compounds) >= 2:
            self.pit_target = None
            return False, None

        planned = (not self.wet_race and not self.dry_pit_blocked
                   and wetness < DRY_PIT_MAX_WET and PIT_LAP > 0
                   and lap >= min(PIT_LAP, o.get("laps_total", 4) - 2))
        if self.pit_target is None and (planned or (worn and car.get("pit_stops", 0) == 0)) \
                and laps_left >= 2:
            if allocation is None:
                allocation = ("soft", "medium", "hard")
            order = ("soft", "medium", "hard") if self.wet_race else ("medium", "hard", "soft")
            self.pit_target = next((key for key in order if key in allocation and
                                    (self.wet_race or key != compound and key not in self.compounds)), None)
            self.stop_count = car.get("pit_stops", 0)
        return self.pit_target is not None, self.pit_target

    def act(self, o):
        car = o.get("self") or {}
        if self.phase != o.get("phase"):
            self.__init__()
            self.phase = o.get("phase")
            self.fuel_at_start = car.get("fuel_kg")
        self.since_start += 1
        weather = o.get("weather") or {}
        # The official starter adds a two-second braking reserve from the rain
        # rate, because track_wetness lags the weather it is about to have.
        wetness = clip(weather.get("track_wetness", 0.0)
                       + weather.get("rain_intensity", 0.0) / 120.0 * 2.0, 0.0, 1.0)
        race = self.phase == "race"
        self.attack = bool(ATTACK_QUALI and not race and wetness < ATTACK_WET_MAX)
        if race:
            self.wet_race |= wetness >= 0.5
        if car.get("pit_state"):
            self.steer, self.offset = 0.0, 0.0
            self.samples.clear()
            self.last_on_track = None
            self.slide_ticks = 0
            return {"throttle": 0.0, "brake": 0.0, "steer": 0.0, "ers_mode": 1,
                    "aero_mode": 0, "pit_request": False, "pit_compound": None}

        rows = (o.get("preview") or {}).get("rows") or []
        curve, ahead_curve, widths = self.geometry(car, rows)
        _trk_map = _match_track(o)
        if _trk_map is not None and isinstance(car.get("s"), (int, float)):
            _L = _trk_map["L"]
            _s0 = car["s"] % _L
            _la = min(17.0, max(10.0, 0.19 * car.get("speed_mps", 0.0)))
            curve = float(_np.interp(_s0, _trk_map["s"], _trk_map["k"]))
            ahead_curve = float(_np.interp((_s0 + _la) % _L, _trk_map["s"], _trk_map["k"]))
            # Dense 6m-spaced lookahead rows up to 360m for exact corner braking without 15m blind spots
            _dists = _np.arange(6.0, 361.0, 6.0)
            _ss = (_s0 + _dists) % _L
            _ks = _np.interp(_ss, _trk_map["s"], _trk_map["k"])
            _gs = _np.interp(_ss, _trk_map["s"], _trk_map["g"])
            _wls = _np.interp(_ss, _trk_map["s"], _trk_map["wl"])
            _wrs = _np.interp(_ss, _trk_map["s"], _trk_map["wr"])
            env_rows = [[float(d), float(k), float(g), float(l), float(r)]
                        for d, k, g, l, r in zip(_dists, _ks, _gs, _wls, _wrs)]
        else:
            env_rows = rows
        grip = tyre_grip(car, wetness)
        fuel_tight = self.fuel_tight(car, o) if race else False
        wet_protection = wet_protection_enabled(o)
        speed_now = car.get("speed_mps", 0.0)
        body_slip_now = abs(math.atan2(car.get("vy", 0.0), max(4.0, abs(car.get("vx", speed_now)))))
        measured_instab_now = body_slip_now > 0.12 or car.get("vx", speed_now) < 0.0
        if car.get("rear_sliding") or (car.get("front_sliding") and measured_instab_now):
            self.slide_ticks += 1
        else:
            self.slide_ticks = 0
        sustained_slide = self.slide_ticks >= SLIDE_CAP_TICKS
        target = speed_envelope(car, env_rows, curve, widths, wetness, grip,
                    attack=self.attack, fuel_tight=fuel_tight, wet_protection=wet_protection,
                    sustained_slide=sustained_slide)
        # v61: a car serving a stop sits behind the pit wall but is still
        # reported as racing with dn ~ 0 (its n is measured in the pit lane's
        # own frame), so the in_lane gate below cannot tell it apart from a car
        # directly ahead. In d17a9145 the pit train pinned our target to 24.3
        # m/s for 10 s (the quadratic gives 24.0 for gap 18 m at 22.2 m/s)
        # while qualifying ran 27.5 -> 72 m/s over the same 243 m, and no
        # on-track rival was inside 125 m. Skip pit-lane cars: drop the
        # explicit pit flags when the payload has them, else fall back to the
        # limiter speed (a car on the racing line only touches exactly 80.0
        # km/h for a tick, and we still react under 14 m).
        rivals = [r for r in (o.get("rivals") or [])
                  if r.get("status") == "racing"
                  and abs(r.get("gap_m", 0.0)) < TRAFFIC_RADIUS
                  and not r.get("in_pit") and not r.get("pit_state")
                  and not (abs(r.get("gap_m", 0.0)) > 14.0
                           and abs((r.get("speed_mps") or 0.0) - PIT_LIMIT_MPS) < 0.5)]
        target = self.traffic(car, rows, rivals, target, wetness, grip, curve, tmap=_trk_map)

        speed = car.get("speed_mps", 0.0)
        # v60: while the near field is unobserved (fresh session pose, rows start
        # at +15 m) do not add speed. See QUALI_BLIND_TICKS for the measurement.
        if not race and self.since_start <= QUALI_BLIND_TICKS:
            target = min(target, speed)
        heading = (car.get("heading_error", 0.0)
                   + 0.35 * math.atan2(car.get("vy", 0.0), max(4.0, car.get("vx", speed))))
        yaw_error = car.get("yaw_rate", speed * curve) - speed * curve
        _dry_lat_boost = 1.75 * clip((0.50 - wetness) / 0.25, 0.0, 1.0)
        turn = steering_angle(ahead_curve, heading, car.get("n", 0.0) - self.offset,
                              yaw_error, speed, grip=grip,
                              sliding=sustained_slide,
                              attack=self.attack,
                              lat_accel=LATERAL_ACCEL + _dry_lat_boost)
        desired = clip(turn / 0.30, -1.0, 1.0)
        self.steer += clip(desired - self.steer, -0.14, 0.14)

        # fuel: handled by Driver.fuel_tight() above (v19); the old duplicate
        # block here re-implemented the same projection after the envelope.
        if fuel_tight:
            target = min(target, 0.93 * speed + 1.5)
        error = target - speed

        # v1 latched this to True for the rest of the race.
        pack = sum(0 < r.get("gap_m", 0.0) < 40.0 for r in rivals)
        if pack >= 3:
            self.caution_ticks = CAUTION_HOLD
        else:
            self.caution_ticks = max(0, self.caution_ticks - 1)

        recovery = (abs(car.get("heading_error", 0.0)) > 0.12
                    or car.get("front_sliding") or car.get("rear_sliding"))
        near_edge = bool(widths) and min(widths[0] - car.get("n", 0.0),
                                         widths[1] + car.get("n", 0.0)) < 2.0
        cautious = (self.blocked or self.caution_ticks > 0 or recovery or near_edge
                    or self.pit_target is not None or fuel_tight)
        if self.attack:
            cautious = near_edge or recovery

        # v105: dry-only wider straight window so the low-drag mode opens earlier.
        # Real logs show low-drag used 23% of straights vs the leader's 50%.
        _kc, _kr = (0.006, 0.0065) if wetness < 0.05 else ((0.0045, 0.0050) if wetness < 0.50 else (0.0035, 0.0040))
        straight = bool(rows) and abs(curve) < _kc and all(
            _usable(r) and abs(r[1]) < _kr for r in rows[:4])
        sliding = bool(car.get("front_sliding") or car.get("rear_sliding"))
        body_slip = abs(math.atan2(car.get("vy", 0.0), max(4.0, abs(car.get("vx", speed)))))
        measured_instability = body_slip > 0.12 or car.get("vx", speed) < 0.0

        # Longitudinal control: convert the speed target into pedals with the
        # published force data when the platform provides it, and fall back to
        # the v1 gain if it does not.
        ers = self.ers_choice(car, straight, error, speed)
        gain = QUALI_FORCE_GAIN if self.attack else None
        if self.attack and not wet_protection:
            gain = PARKLAND_QUALI_FORCE_GAIN
        if wet_protection and not self.attack and wetness > ATTACK_WET_MAX:
            severity = wet_corner_severity(curve)
            for row in rows:
                if _usable(row) and 0 < row[0] <= WET_RESPONSE_LOOKAHEAD:
                    severity = max(severity, wet_corner_severity(row[1]))
            if severity > 0:
                response = clip((wetness - ATTACK_WET_MAX) / 0.25, 0.0, 1.0)
                gain = FORCE_GAIN + (WET_FORCE_GAIN - FORCE_GAIN) * response * severity
        pedals = force_command(car, target, ers, gain=gain)
        if pedals is None:
            error += 0.20 if wetness < 0.5 and not cautious else 0.0
            response = CAUTION_RESPONSE if cautious else OPEN_RESPONSE
            throttle = clip(response * (error + 0.12), 0.0, 1.0) if error >= -0.12 else 0.0
            brake = clip(-0.20 * (error + 0.12), 0.0, 1.0)
        else:
            throttle, brake = pedals

        _abs_hd = abs(car.get("heading_error", 0.0))
        if fuel_tight:
            throttle = min(throttle, 0.60)
        if _abs_hd > 0.35:
            throttle = 0.0
        elif _abs_hd > 0.22:
            throttle = min(throttle, 0.35)
        if sustained_slide or (sliding and _abs_hd > 0.14):
            throttle = min(throttle, SLIDE_CAP)

        # v1 required a sixth preview field to be truthy, so low-drag aero could
        # stay disabled for a whole race. Aero now follows the straight test and
        # only uses the field when the platform actually publishes it.
        aero_ok = all((not _usable(r)) or len(r) <= 5 or bool(r[5]) for r in rows[:4])
        # v59: the `wetness < 0.45` term is removed. Low-drag aero is a
        # straight-line device and the gate below already requires `straight`
        # (|k| < 0.0025) with the brakes off, so the wet term bought no grip
        # back and only cost top speed. Measured 24936b51 (parkland, wetness
        # 0.9-1.0): we ran aero_mode=0 for 0/2573 lap-2 frames and 309 km/h,
        # the race winner ran aero_mode=1 for 799/2459 frames (32.5%) at the
        # same wetness and reached 334 km/h; our straight-line downforce was
        # 8241 N vs 5604 N (+47%), drag 3305 vs 2955 N. Same car, dry 217ac41f:
        # df/v^2 1.279 -> 0.735 and drag/v^2 0.517 -> 0.397 when aero=1, so the
        # device is worth 23% of the drag coefficient. Lap-2 delta to the
        # winner grew monotonically on every straight (0.12 -> 0.80 s) and was
        # flat in the corners: 5.01 s of the 5.01 s lap deficit was straight.
        aero = (not sliding and straight and brake < 0.05 and speed > 31
                and len(rows) >= 4 and aero_ok)

        # Manual overtake mode: the platform only reports it as available once a
        # detection line has granted it, so asking for it when offered is safe.
        override = bool(USE_OVERRIDE and car.get("override_available")) and race and not sliding

        pit, compound = self.pit(o, car, widths, wetness)
        return {
            "throttle": throttle, "brake": brake, "steer": self.steer,
            "ers_mode": ers, "aero_mode": int(aero), "override": override,
            "pit_request": pit, "pit_compound": compound,
        }


_driver = Driver()


def init(context=None):
    global _driver
    _load_maps(context)
    _driver = Driver()


def act(observation):
    return _driver.act(observation)


# The rules document (rsi-racing-4.4) calls the entry point onTick; the Python
# starter used act. Expose both so the submission cannot fail on a naming change.
def onTick(observation):
    return _driver.act(observation)
