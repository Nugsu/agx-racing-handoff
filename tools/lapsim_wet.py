"""lapsim.py — drive our submitted agent.py through the reference 147-parameter
physics model (agx_racing_gpusim/sim/ref) and time a single flying lap.

Why this exists: the GPU build needs Linux + nvcc + MSVC, none of which this
machine has. The bundled *Python reference model* runs here as-is, so we can do
offline A/B on one car and see the lap time in seconds instead of waiting two
hours for a match.

Fidelity: the model is documented at ~2% lap-time error vs online. Treat the
absolute number as a guide and the *difference between two runs* as the signal;
calibrate the force scales once against a known online lap (see --target).

Usage:
  python tools/lapsim.py                       # parkland, current design/agent
  python tools/lapsim.py --track highland --target 121.7
"""
import argparse
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# 兼容两种布局：仓库内（../agx_racing_gpusim/sim/ref）与交接包内（../sim/ref）
SIM_CANDIDATES = [os.path.join(ROOT, "simulator", "sim", "ref"),               # 交接包/仓库内
                  os.path.join(ROOT, "sim", "ref"),                            # 扁平 sim/
                  os.path.join(ROOT, "..", "agx_racing_gpusim", "sim", "ref")] # 原始目录
SIM = next((c for c in SIM_CANDIDATES if os.path.isdir(c)), SIM_CANDIDATES[0])
sys.path.insert(0, os.path.abspath(SIM))

import model as MD          # noqa: E402
from track import Track     # noqa: E402

PREVIEW_ROWS = 24
SPACING = 15.0
DECISION_HZ = 30.0


def _f(x, default=0.0):
    try:
        a = np.asarray(x, dtype=float)
        return float(a.max()) if a.ndim else float(a)
    except Exception:
        return default


def load_agent(name="agent.py"):
    import importlib.util
    spec = importlib.util.spec_from_file_location("agent_under_test", os.path.join(ROOT, name))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.init({})
    return mod


def track_rows(trk, s, widths=None):
    rows = []
    n = len(trk.s)
    for k in range(1, PREVIEW_ROWS + 1):
        dist = SPACING * k
        ss = (s + dist) % trk.L
        i = int(np.searchsorted(trk.s, ss)) % n
        rows.append([dist, float(trk.kappa[i]), float(trk.grade[i]),
                     float(trk.wl[i]), float(trk.wr[i])])
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--track", default="parkland")
    ap.add_argument("--target", type=float, default=None, help="known online flying-lap time, s")
    ap.add_argument("--drive-scale", type=float, default=1.0)
    ap.add_argument("--brake-scale", type=float, default=1.0)
    ap.add_argument("--start-speed", type=float, default=45.0)
    ap.add_argument("--wet", type=float, default=0.0)
    ap.add_argument("--agent", default="agent.py")
    ap.add_argument("--max-t", type=float, default=400.0)
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="override a module-level constant in agent.py, e.g. --set LATERAL_ACCEL=28")
    args = ap.parse_args()

    design = json.load(open(os.path.join(ROOT, "design.json")))["design"]
    car = MD.Car(design, args.track)
    trk = Track(args.track)
    agent = load_agent(args.agent)
    for item in args.set:
        name, _, val = item.partition("=")
        if not hasattr(agent, name):
            raise SystemExit(f"agent.py has no constant {name!r}")
        setattr(agent, name, float(val))
        print(f"override {name} = {val}")

    s0, n0, i0 = trk.project(float(trk.x[0]), float(trk.y[0]))
    st = MD.new_state(car, float(trk.x[0]), float(trk.y[0]), float(trk.hdg[0]),
                      args.start_speed, fuel=design["power_unit"]["fuel_load_kg"])
    env = {"wet": args.wet, "air": 24.0, "trk_t": 34.0 - 8.0 * args.wet}

    t = 0.0
    dt = 1.0 / DECISION_HZ
    dist_total = 0.0
    laps_done = 0
    trace = []
    prev_s = s0
    hint = i0
    off_ticks = 0
    rho = 1.2
    cda = 1.35

    while laps_done < 1 and t < args.max_t:
        s, n, idx = trk.project(st.x, st.y, hint=hint)
        hint = idx
        head_track = float(trk.hdg[idx % len(trk.s)])
        heading_err = (st.yaw - head_track + math.pi) % (2 * math.pi) - math.pi
        v = math.hypot(st.vx, st.vy)
        if s < prev_s - trk.L * 0.5:
            laps_done += 1
        prev_s = s
        half = float(trk.wl[hint] if n >= 0 else trk.wr[hint])
        if abs(n) > half + 0.9:
            off_ticks += 1

        rows = track_rows(trk, s)
        obs = {
            "game_id": "racing", "seat": 0, "decision": True, "tick": st.tick, "time": t,
            "hold_ticks": 2, "laps_total": 4, "position": 1,
            "self": {
                "speed_mps": v, "vx": st.vx, "vy": st.vy, "yaw_rate": float(st.r),
                "n": float(n), "heading_error": float(heading_err), "s": float(s),
                "distance": dist_total, "lap": 1,
                "tyre_wear": [(_f(st.wear))] * 4, "tyre_temp_c": [(_f(st.ts, 90.0))] * 4,
                "compound": car.compound_key, "fuel_kg": _f(st.fuel, 9.0),
                "ers_soc_mj": _f(st.soc, 3.0), "pu_temp_c": 95.0, "pit_stops": 0, "pit_state": False,
                "front_sliding": False, "rear_sliding": False, "status": "racing",
                "effective_mass_kg": float(car.mass_props(st.fuel)[0]),
                "drag_n": 0.5 * rho * cda * v * v,
                "rolling_resistance_n": 0.012 * car.mass_props(st.fuel)[0] * 9.80665,
                "drive_force_n": [6000.0 * args.drive_scale, 9000.0 * args.drive_scale,
                                  12000.0 * args.drive_scale, 14000.0 * args.drive_scale],
                "brake_force_max_n": 42000.0 * args.brake_scale,
            },
            "preview": {"columns": ["distance_m", "curvature_1pm", "grade", "half_width_left_m",
                                    "half_width_right_m"], "rows": rows},
            "rivals": [],
            "weather": {"track_wetness": args.wet, "rain_intensity": 0.0, "air_temp_c": 24.0,
                        "track_temp_c": 34.0 - 8.0 * args.wet, "condition": "dry"},
            "forecast": {"condition": "dry", "rain_probability": 0.0},
            "tyres": {"allocation": ["soft", "medium", "hard"]},
            "phase": "race", "phase_tick": st.tick,
            "track_length_m": trk.L, "rules_version": "rsi-racing-4.4",
        }
        a = agent.act(obs)
        act = {"throttle": float(a.get("throttle", 0.0)), "brake": float(a.get("brake", 0.0)),
               "steer": float(a.get("steer", 0.0)), "ers_mode": int(a.get("ers_mode", 1)),
               "aero_mode": int(a.get("aero_mode", 0)), "override": bool(a.get("override", False))}
        MD.tick(car, trk, st, act, env, dt_tick=1.0 / 60.0, substeps=2)
        MD.tick(car, trk, st, act, env, dt_tick=1.0 / 60.0, substeps=2)
        dist_total += abs(st.vx) * dt
        t += dt
        if int(t * 10) % 50 == 0:
            trace.append((round(t, 1), round(v, 1), round(s, 0), act["throttle"], act["brake"]))

    off = off_ticks
    v_end = math.hypot(st.vx, st.vy)
    print(f"track={args.track} w={args.wet:.2f} agent={args.agent}  lap={t:.2f}s  laps={laps_done}  v_end={v_end:.1f}  "
          f"fuel={_f(st.fuel):.2f}  wear={_f(st.wear):.3f}  off={off}")
    if args.target:
        print(f"  online target {args.target:.2f}s -> diff {t - args.target:+.2f}s "
              f"({(t / args.target - 1) * 100:+.1f}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
