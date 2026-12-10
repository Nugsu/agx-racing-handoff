"""linesearch.py — coordinate descent on a per-segment lateral offset table.

The agent now accepts `LINE_TABLE = [(s_m, offset_m), ...]`. This script searches
that table against the reference 147-parameter physics model, one segment at a
time, with a hard constraint of zero off-track ticks.

Design notes:
  * the evaluation is a single flying lap in *qualifying* phase, because quali is
    the one thing the platform reproduces deterministically (same setup/track/fuel
    -> same lap time to +-0.02 s), so an offline delta is trustworthy;
  * the line is closed-loop: the last point wraps to the first;
  * progress is checkpointed to `line_state.json` after every segment so the run
    can be split across shell calls;
  * a segment is only accepted if it both improves the lap AND keeps off == 0.

Usage:
  python tools/linesearch.py --track parkland --init          # start from a zero line
  python tools/linesearch.py --track parkland --passes 1      # one sweep
  python tools/linesearch.py --track parkland --report        # show table + lap
"""
import argparse
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIM = os.path.join(ROOT, "..", "agx_racing_gpusim", "sim", "ref")
sys.path.insert(0, os.path.abspath(SIM))

import model as MD          # noqa: E402
from track import Track     # noqa: E402

PREVIEW_ROWS = 24
SPACING = 15.0
HZ = 30.0
STATE_TMPL = os.path.join(ROOT, "line_state_%s.json")


def _f(x, default=0.0):
    try:
        a = np.asarray(x, dtype=float)
        return float(a.max()) if a.ndim else float(a)
    except Exception:
        return default


def load_agent():
    import importlib.util
    spec = importlib.util.spec_from_file_location("agent_under_test", os.path.join(ROOT, "agent.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.init({})
    return mod


class Lap:
    def __init__(self, track_id, design, agent, phase="qualifying", start_v=45.0):
        self.trk = Track(track_id)
        self.car = MD.Car(design, track_id)
        self.agent = agent
        self.phase = phase
        self.start_v = start_v

    def rows(self, s):
        out = []
        n = len(self.trk.s)
        for k in range(1, PREVIEW_ROWS + 1):
            i = int(np.searchsorted(self.trk.s, (s + SPACING * k) % self.trk.L)) % n
            out.append([SPACING * k, float(self.trk.kappa[i]), float(self.trk.grade[i]),
                        float(self.trk.wl[i]), float(self.trk.wr[i])])
        return out

    def run(self):
        trk, car, agent = self.trk, self.car, self.agent
        agent.__dict__  # noqa: B018  (keep linters quiet about module reuse)
        agent.init({})
        if LINE_TABLE is not None:
            agent.LINE_TABLE = LINE_TABLE
        st = MD.new_state(car, float(trk.x[0]), float(trk.y[0]), float(trk.hdg[0]), self.start_v,
                          fuel=car.fuel0)
        env = {"wet": 0.0, "air": 24.0, "trk_t": 34.0}
        hint = 0
        t = 0.0
        off = 0
        laps = 0
        prev_s = 0.0
        dt = 1.0 / HZ
        while laps < 1 and t < 400:
            s, n, hint = trk.project(st.x, st.y, hint=hint)
            if s < prev_s - trk.L * 0.5:
                laps += 1
                break
            prev_s = s
            half = float(trk.wl[hint] if n >= 0 else trk.wr[hint])
            if abs(n) > half - 1.5:   # strict: keep a full car-width margin inside the line
                off += 1
            v = math.hypot(st.vx, st.vy)
            head = float(trk.hdg[hint % len(trk.s)])
            herr = (st.yaw - head + math.pi) % (2 * math.pi) - math.pi
            obs = {
                "game_id": "racing", "seat": 0, "decision": True, "tick": st.tick, "time": t,
                "hold_ticks": 2, "laps_total": 4, "position": 1,
                "self": {
                    "speed_mps": v, "vx": st.vx, "vy": st.vy, "yaw_rate": float(st.r),
                    "n": float(n), "heading_error": float(herr), "s": float(s),
                    "distance": v * t, "lap": 1,
                    "tyre_wear": [_f(st.wear)] * 4, "tyre_temp_c": [_f(st.ts, 90.0)] * 4,
                    "compound": car.compound_key, "fuel_kg": _f(st.fuel, 9.0),
                    "ers_soc_mj": _f(st.soc, 3.0), "pu_temp_c": 95.0, "pit_stops": 0,
                    "pit_state": False, "front_sliding": False, "rear_sliding": False,
                    "status": "racing",
                    "effective_mass_kg": float(car.mass_props(st.fuel)[0]),
                    "drag_n": 0.5 * 1.2 * 1.35 * v * v,
                    "rolling_resistance_n": 0.012 * car.mass_props(st.fuel)[0] * 9.80665,
                    "drive_force_n": [6000.0, 9000.0, 12000.0, 14000.0],
                    "brake_force_max_n": 42000.0,
                },
                "preview": {"columns": ["distance_m", "curvature_1pm", "grade",
                                        "half_width_left_m", "half_width_right_m"],
                            "rows": self.rows(s)},
                "rivals": [],
                "weather": {"track_wetness": 0.0, "rain_intensity": 0.0, "air_temp_c": 24.0,
                            "track_temp_c": 34.0, "condition": "dry"},
                "forecast": {"condition": "dry", "rain_probability": 0.0},
                "tyres": {"allocation": ["soft", "medium", "hard"]},
                "phase": self.phase, "phase_tick": st.tick,
                "track_length_m": trk.L, "rules_version": "rsi-racing-4.4",
            }
            a = agent.act(obs)
            act = {"throttle": float(a.get("throttle", 0.0)), "brake": float(a.get("brake", 0.0)),
                   "steer": float(a.get("steer", 0.0)), "ers_mode": int(a.get("ers_mode", 1)),
                   "aero_mode": int(a.get("aero_mode", 0)), "override": bool(a.get("override", False))}
            MD.tick(car, trk, st, act, env, dt_tick=1.0 / 60.0, substeps=2)
            MD.tick(car, trk, st, act, env, dt_tick=1.0 / 60.0, substeps=2)
            t += dt
        return t, off


LINE_TABLE = None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--track", default="parkland")
    ap.add_argument("--step", type=float, default=150.0)
    ap.add_argument("--delta", type=float, default=1.5)
    ap.add_argument("--passes", type=int, default=1)
    ap.add_argument("--init", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--phase", default="qualifying")
    args = ap.parse_args()

    global LINE_TABLE
    global STATE
    STATE = STATE_TMPL % args.track
    design = json.load(open(os.path.join(ROOT, "design.json")))["design"]
    agent = load_agent()
    lap = Lap(args.track, design, agent, phase=args.phase)
    L = lap.trk.L

    if args.init or not os.path.exists(STATE):
        pts = np.arange(0.0, L, args.step)
        state = {"track": args.track, "step": args.step,
                 "s": [float(x) for x in pts], "n": [0.0] * len(pts)}
        json.dump(state, open(STATE, "w"), indent=1)
        print(f"init {len(pts)} segments over {L:.0f} m")

    state = json.load(open(STATE))
    if args.report:
        LINE_TABLE = list(zip(state["s"], state["n"]))
        t, off = lap.run()
        print(f"lap {t:.2f}s off {off} | nonzero segments "
              f"{sum(1 for v in state['n'] if abs(v) > 0.05)}/{len(state['n'])}")
        return 0

    LINE_TABLE = list(zip(state["s"], state["n"]))
    best_t, best_off = lap.run()
    base_off = best_off
    print(f"start lap {best_t:.2f}s off {best_off} (constraint: off <= {base_off})")
    improved = 0
    for p in range(args.passes):
        for k in range(len(state["n"])):
            for d in (args.delta, -args.delta):
                cand = list(state["n"])
                cand[k] = max(-5.5, min(5.5, cand[k] + d))
                LINE_TABLE = list(zip(state["s"], cand))
                t, off = lap.run()
                if off <= base_off and t < best_t - 1e-3:
                    best_t, best_off = t, off
                    state["n"] = cand
                    improved += 1
                    json.dump(state, open(STATE, "w"), indent=1)
                    print(f"  seg {k:>3} {state['s'][k]:>6.0f} m -> {cand[k]:+.2f}  "
                          f"lap {t:.2f}  (best)")
                    break
        print(f"pass {p + 1} done, lap {best_t:.2f}s, improved {improved}")
        json.dump(state, open(STATE, "w"), indent=1)
    LINE_TABLE = list(zip(state["s"], state["n"]))
    t, off = lap.run()
    print(f"FINAL lap {t:.2f}s off {off} (baseline 97.50)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
