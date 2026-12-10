"""Local self-test for the Formula Racing driver.

The official simulator is not available here, so these are behavioural
fixtures, not lap times. They answer three questions only:

  1. does the driver ever raise on a plausible (or malformed) observation?
  2. do the targeted repairs actually change the decision they were meant to?
  3. where does v2 disagree with v1, so the diff is auditable before submission?

Run:  python selftest.py
"""

import importlib.util
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


v2 = load("agent_v2", "agent.py")
v1 = load("agent_v1", "agent_v1_baseline.py")

TRACK = 3000.0


def rows(profile, spacing=5.0, count=40, width=7.5, extra=None):
    """profile(i) -> curvature at row i. Rows: [d, curvature, grade, left, right, ...]"""
    out = []
    for i in range(count):
        row = [spacing * (i + 1), profile(i), 0.0, width, width]
        if extra is not None:
            row.append(extra)
        out.append(row)
    return out


STRAIGHT = lambda i: 0.0
BEND = lambda i: 0.012 if i > 3 else 0.0
TIGHT = lambda i: 0.05 if i > 2 else 0.0


def obs(phase="race", speed=55.0, n=0.0, heading=0.0, wetness=0.0, lap=1,
        laps_total=4, distance=0.0, speed_rows=None, fuel=60.0, wear=0.10,
        compound="soft", pit_stops=0, pit_state=False, allocation=None,
        rivals=(), gain=0.0, yaw_rate=None, ers=2.0, front_slide=False,
        rear_slide=False, extra_self=None, rain=0.0):
    car = {
        "speed_mps": speed, "n": n, "heading_error": heading,
        "vx": speed * math.cos(heading), "vy": speed * math.sin(heading),
        "yaw_rate": speed * gain if yaw_rate is None else yaw_rate,
        "tyre_wear": [wear] * 4, "tyre_temp_c": [90.0] * 4,
        "compound": compound, "fuel_kg": fuel, "pit_stops": pit_stops,
        "pit_state": pit_state, "lap": lap, "distance": distance, "s": distance % TRACK,
        "ers_soc_mj": ers, "pu_temp_c": 95.0,
        "front_sliding": front_slide, "rear_sliding": rear_slide,
    }
    if extra_self:
        car.update(extra_self)
    return {
        "phase": phase,
        "laps_total": laps_total,
        "track_length_m": TRACK,
        "weather": {"track_wetness": wetness, "rain_intensity": rain},
        "tyres": {"allocation": allocation if allocation is not None else ["soft", "medium", "hard"]},
        "preview": {"rows": speed_rows if speed_rows is not None else rows(STRAIGHT)},
        "rivals": list(rivals),
        "self": car,
    }


def drive(module, observation, ticks=1):
    module.init({})
    action = None
    for _ in range(ticks):
        action = module.act(observation)
    return action


FAILS = []


def check(name, condition, detail=""):
    status = "ok  " if condition else "FAIL"
    print(f"  [{status}] {name}{('  ' + detail) if detail else ''}")
    if not condition:
        FAILS.append(name)


# ---------------------------------------------------------------- fixtures
print("\n1. Straight line: full throttle, no brake, near-zero steer")
a = drive(v2, obs(speed=60.0))
check("throttle >= 0.9", a["throttle"] >= 0.9, f"got {a['throttle']:.2f}")
check("brake == 0", a["brake"] == 0.0, f"got {a['brake']:.2f}")
check("|steer| < 0.05", abs(a["steer"]) < 0.05, f"got {a['steer']:.3f}")

print("\n2. Tight corner at speed: the envelope must slow the car")
a = drive(v2, obs(speed=60.0, speed_rows=rows(TIGHT)))
check("brake applied", a["brake"] > 0.2, f"got {a['brake']:.2f}")
check("throttle released", a["throttle"] < 0.2, f"got {a['throttle']:.2f}")

print("\n3. Qualifying attack mode raises the target speed (same state, envelope only)")
car_state = {"speed_mps": 45.0, "heading_error": 0.0, "n": 0.0, "fuel_kg": 50.0}
race_rows = rows(BEND)
tgt_race = v2.speed_envelope(car_state, race_rows, 0.0, (7.5, 7.5), 0.0, 1.0, attack=False)
tgt_quali = v2.speed_envelope(car_state, race_rows, 0.0, (7.5, 7.5), 0.0, 1.0, attack=True)
check("attack target > race target", tgt_quali > tgt_race,
      f"{tgt_quali:.2f} vs {tgt_race:.2f} m/s  (+{tgt_quali - tgt_race:.2f})")

print("\n4. Rain arrives: the driver can now actually request a wet tyre")
wet_obs = obs(speed=40.0, wetness=0.85, lap=2, pit_stops=0,
              allocation=["soft", "medium", "hard", "wet", "intermediate"])
v2.init({})
first = v2.act(obs(speed=50.0, wetness=0.85, lap=1,
                   allocation=["soft", "medium", "hard", "wet", "intermediate"]))
second = v2.act(wet_obs)
check("requests a wet compound", bool(second["pit_request"]) and "wet" in str(second["pit_compound"]).lower(),
      f"pit_request={second['pit_request']} compound={second['pit_compound']}")
v1.init({})
v1_first = v1.act(obs(speed=50.0, wetness=0.85, lap=1))
v1_second = v1.act(wet_obs)
print(f"  [info] v1 could only ask for {v1_second['pit_compound']!r} on the same state")

print("\n5. Dense-pack caution decays instead of latching for the whole race")
v2.init({})
pack = [{"gap_m": 12.0, "dn": 0.2, "speed_mps": 48.0, "status": "racing"},
        {"gap_m": 18.0, "dn": -0.4, "speed_mps": 47.0, "status": "racing"},
        {"gap_m": 26.0, "dn": 0.9, "speed_mps": 46.0, "status": "racing"}]
for i in range(5):
    v2.act(obs(speed=50.0, distance=200.0 + i * 3, rivals=pack))
held = v2._driver.caution_ticks
for i in range(v2.CAUTION_HOLD + 20):
    v2.act(obs(speed=50.0, distance=400.0 + i * 3, rivals=[]))
check("caution flag was set by the pack", held > 0, f"held={held}")
check("caution flag clears in clear air", v2._driver.caution_ticks == 0,
      f"ticks={v2._driver.caution_ticks}")
v1.init({})
for i in range(5):
    v1.act(obs(speed=50.0, distance=200.0 + i * 3, rivals=pack))
for i in range(200):
    v1.act(obs(speed=50.0, distance=400.0 + i * 3, rivals=[]))
print(f"  [info] v1 dense_traffic is still {v1._driver.dense_traffic} after 200 clear ticks")

print("\n6. A per-lap distance reset must not fake a fuel emergency")
v2.init({})
v2.act(obs(speed=55.0, distance=2900.0, lap=3, fuel=30.0))
after = v2.act(obs(speed=55.0, distance=40.0, lap=4, fuel=29.9))
check("no fuel-saving cut right after the lap line", after["throttle"] > 0.85,
      f"throttle={after['throttle']:.2f}")

print("\n7. Low-drag aero still engages when the preview has only five fields")
v2.init({})
a5 = v2.act(obs(speed=60.0, speed_rows=rows(STRAIGHT, count=8)))
check("aero_mode == 1 on a straight, 5-field rows", a5["aero_mode"] == 1, f"got {a5['aero_mode']}")
v2.init({})
a6 = v2.act(obs(speed=60.0, speed_rows=rows(STRAIGHT, count=8, extra=False)))
check("aero_mode == 0 when the platform flags it unavailable", a6["aero_mode"] == 0, f"got {a6['aero_mode']}")
v2.init({})
a7 = v2.act(obs(speed=60.0, wetness=1.0, speed_rows=rows(STRAIGHT, count=8)))
check("aero_mode == 1 on a straight at full wetness (v59)", a7["aero_mode"] == 1, f"got {a7['aero_mode']}")
v2.init({})
a8 = v2.act(obs(speed=60.0, wetness=1.0, front_slide=True, speed_rows=rows(STRAIGHT, count=8)))
check("aero_mode == 0 while sliding even at full wetness", a8["aero_mode"] == 0, f"got {a8['aero_mode']}")

print("\n8. Randomised robustness: 3000 observations, malformed included")
random.seed(7)
v2.init({})
crashes = 0
first_bad = None
for i in range(3000):
    try:
        o = obs(
            phase=random.choice(["race", "qualifying", "race"]),
            speed=random.uniform(0, 75), n=random.uniform(-4, 4),
            heading=random.uniform(-0.8, 0.8), wetness=random.uniform(0, 1),
            lap=random.randint(1, 4), distance=random.uniform(0, TRACK),
            fuel=random.uniform(0, 60), wear=random.uniform(0, 1),
            compound=random.choice(["soft", "medium", "hard", "wet"]),
            pit_stops=random.randint(0, 2), pit_state=random.random() < 0.05,
            speed_rows=random.choice([rows(STRAIGHT), rows(BEND), rows(TIGHT),
                                      rows(STRAIGHT, count=2), []]),
            rivals=[{"gap_m": random.uniform(-20, 120), "dn": random.uniform(-3, 3),
                     "speed_mps": random.uniform(10, 70), "status": "racing"} for _ in range(4)],
            ers=random.uniform(0, 4), front_slide=random.random() < 0.1,
            rear_slide=random.random() < 0.1)
        if i % 7 == 0:  # strip optional fields entirely
            o["self"].pop("vx", None)
            o["self"].pop("pu_temp_c", None)
            o.pop("tyres", None)
        act = v2.act(o)
        for key, lo, hi in (("throttle", 0, 1), ("brake", 0, 1), ("steer", -1, 1)):
            if not lo <= act[key] <= hi:
                raise AssertionError(f"{key}={act[key]}")
    except Exception as exc:  # noqa: BLE001
        crashes += 1
        first_bad = first_bad or f"{type(exc).__name__}: {exc}"
check("zero exceptions", crashes == 0, f"{crashes} crashes, first={first_bad}")

print("\n9. Force-based pedals replace the blind throttle gain")
force_car = {"effective_mass_kg": 800.0, "drag_n": 2000.0, "rolling_resistance_n": 300.0,
             "drive_force_n": [3000.0, 6000.0, 9000.0, 12000.0], "brake_force_max_n": 20000.0}
v2.init({})
a = v2.act(obs(speed=50.0, extra_self=force_car))
drive = force_car["drive_force_n"][a["ers_mode"]]
top = v2.DRY_TOP
expected = min(1.0, (v2.FORCE_GAIN * (top - 50.0) * 800.0 + 2300.0) / drive)
check("throttle equals force-need / available force", abs(a["throttle"] - expected) < 0.02,
      f"{a['throttle']:.3f} vs {expected:.3f} at ers={a['ers_mode']}")

print("\n10. Braking is sized by brake_force_max_n, not by a fixed gain")
v2.init({})
a = v2.act(obs(speed=70.0, speed_rows=rows(TIGHT), extra_self=force_car))
check("brake applied, throttle closed", a["brake"] > 0.1 and a["throttle"] == 0.0,
      f"brake={a['brake']:.2f} throttle={a['throttle']:.2f}")

print("\n11. Missing force fields fall back to the v1 gain (no crash, no silence)")
heavy = {"effective_mass_kg": 1200.0, "drag_n": 2000.0, "rolling_resistance_n": 300.0,
         "drive_force_n": [3000.0, 6000.0, 9000.0, 12000.0], "brake_force_max_n": 20000.0}
v2.init({})
a_fallback = v2.act(obs(speed=v2.DRY_TOP - 2.0))
v2.init({})
a_force = v2.act(obs(speed=v2.DRY_TOP - 2.0, extra_self=heavy))
check("fallback still commands throttle", 0.0 < a_fallback["throttle"] <= 1.0,
      f"{a_fallback['throttle']:.3f}")
check("force path asks for exactly the force it needs, not a full throttle",
      a_force["throttle"] < a_fallback["throttle"] - 0.1,
      f"{a_force['throttle']:.3f} vs {a_fallback['throttle']:.3f}")

print("\n12. ERS uses all four modes, not just 1 and 2")
v2.init({})
low = v2.act(obs(speed=50.0, ers=0.05))
v2.init({})
full = v2.act(obs(speed=50.0, ers=2.5))
v2.init({})
corner = v2.act(obs(speed=40.0, speed_rows=rows(lambda i: 0.02), ers=2.5, gain=0.02))
check("empty battery harvests (0)", low["ers_mode"] == 0, f"got {low['ers_mode']}")
check("straight with charge deploys fully (3)", full["ers_mode"] == 3, f"got {full['ers_mode']}")
check("cornering is neutral (1)", corner["ers_mode"] == 1, f"got {corner['ers_mode']}")

print("\n13. Manual overtake mode is requested only in the race, only when offered")
v2.init({})
race_ov = v2.act(obs(speed=50.0, extra_self={"override_available": True}))
v2.init({})
quali_ov = v2.act(obs(phase="qualifying", speed=50.0, extra_self={"override_available": True}))
v2.init({})
no_ov = v2.act(obs(speed=50.0))
check("race: override requested", race_ov["override"] is True)
check("qualifying: override not requested", quali_ov["override"] is False)
check("not offered: override not requested", no_ov["override"] is False)

print("\n14. v1 vs v2: throttle command in clear air at the same cruise state")
pack = [{"gap_m": 20.0, "dn": 0.1, "speed_mps": 45.0, "status": "racing"},
        {"gap_m": 24.0, "dn": -0.6, "speed_mps": 45.0, "status": "racing"},
        {"gap_m": 30.0, "dn": 1.1, "speed_mps": 45.0, "status": "racing"}]
v1.init({})
v2.init({})
for _ in range(5):  # both drivers see a dense pack
    v1.act(obs(speed=50.0, distance=300.0, rivals=pack))
    v2.act(obs(speed=50.0, distance=300.0, rivals=pack))
for i in range(60):  # then 60 ticks in clear air
    clear = obs(speed=50.0, distance=400.0 + i * 8, rivals=[])
    v1.act(clear)
    v2.act(clear)
cruise = obs(speed=66.5, distance=900.0, rivals=[], speed_rows=rows(STRAIGHT, count=8))
a1 = v1.act(cruise)
a2 = v2.act(cruise)
print(f"  [info] clear-air cruise, target ~67 m/s, actual 66.5 m/s")
print(f"  [info] v1 throttle {a1['throttle']:.3f}   v2 throttle {a2['throttle']:.3f}")
check("v2 commands more throttle than the latched v1", a2["throttle"] > a1["throttle"] + 0.05,
      f"+{a2['throttle'] - a1['throttle']:.3f}")
check("v2 keeps the +0.20 dry error offset", a2["throttle"] > 0.35, f"{a2['throttle']:.3f}")

print("\n" + ("ALL CHECKS PASSED" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
sys.exit(1 if FAILS else 0)
