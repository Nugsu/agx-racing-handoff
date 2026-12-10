"""Formula driver with a curvature envelope, lane checks and weather-aware pit stops."""

from collections import deque
import math


DRY_TOP = 67.0
WET_TOP = 59.0
LATERAL_ACCEL = 11.75
BRAKE_ACCEL = 7.20
PASS_ENABLED = True
DRY_PIT_LAP = 2


def clip(value, low, high):
    return max(low, min(high, value))


def steering_angle(curvature, heading, lateral_error, yaw_error):
    correction = clip(-0.054 * lateral_error, -0.26, 0.26)
    return math.atan(3.4 * curvature) + 0.72 * (correction - heading) - clip(0.025 * yaw_error, -0.025, 0.025)


def tyre_grip(car, wetness):
    wear = max(car["tyre_wear"], default=0.0)
    heat = max(car.get("tyre_temp_c", ()), default=85.0)
    hot_loss = min(0.12, 0.002 * max(0.0, heat - 112.0))
    compound = {"soft": 1.025, "medium": 1.0, "hard": 0.97}.get(car.get("compound"), 1.0)
    return (1 - 0.48 * wetness) * max(0.67, 1 - 0.33 * wear) * (1 - hot_loss) * compound


def speed_envelope(car, rows, curvature, widths, wetness, grip):
    speed = car["speed_mps"]
    top = DRY_TOP - (DRY_TOP - WET_TOP) * min(1.0, 1.5 * wetness)
    sliding = bool(car.get("front_sliding") or car.get("rear_sliding"))
    # Slip lowers the geometry-based budget, not the current speed each tick.
    lateral = LATERAL_ACCEL * grip * (0.82 if sliding else 1.0)
    heavy_rain = clip((wetness - 0.62) / 0.22, 0.0, 1.0)
    lateral_use = min(1.0, speed**2 * abs(curvature) / max(lateral, 0.1))
    braking = BRAKE_ACCEL * grip * (1 - 0.12 * lateral_use) * (0.85 if sliding else 1.0)
    now_margin = 1 - 0.09 * heavy_rain if widths and min(widths) < 7.25 else 1
    speed_sq = min(top**2, lateral * now_margin / max(abs(curvature), 0.0008))
    margin = (6.5 + 0.10 * speed) if wetness < 0.5 else (8.5 + 0.12 * speed)
    for distance, curve, grade, left, right, *_ in rows:
        narrow_or_downhill = min(left, right) < 7.25 or grade < -0.035
        corner_margin = 1 - 0.09 * heavy_rain if narrow_or_downhill else 1
        corner_sq = lateral * corner_margin / max(abs(curve), 0.0008)
        approach_sq = corner_sq + 2 * braking * max(0.0, distance - margin)
        speed_sq = min(speed_sq, approach_sq)
    target = math.sqrt(speed_sq)

    heading = car["heading_error"]
    n = car["n"]
    if widths:
        lateral_rate = car.get("vx", speed) * math.sin(heading) + car.get("vy", 0.0) * math.cos(heading)
        projected = n + (0.24 + 0.08 * heavy_rain) * lateral_rate
        edge_margin = min(widths[0] - max(n, projected), widths[1] + min(n, projected))
        if edge_margin < 1.2:
            target = min(target, clip(22.0 + 12.0 * edge_margin, 12.0, 37.0))
        edge_factor = clip((1.8 - edge_margin) / 1.8, 0.0, 1.0)
        target *= 1 - 0.22 * heavy_rain * edge_factor
    if abs(heading) > 0.18:
        target = min(target, clip(43.0 - 65.0 * (abs(heading) - 0.18), 12.0, 43.0))
    if car["fuel_kg"] < 4.0:
        target = min(target, 31.0)
    return target


class Driver:
    def __init__(self):
        self.phase = None
        self.samples = deque()
        self.steer = 0.0
        self.offset = 0.0
        self.wet_race = False
        self.pit_target = None
        self.stop_count = 0
        self.compounds = set()
        self.last_on_track = None
        self.fuel_at_start = None
        self.dense_traffic = False

    def geometry(self, car, rows):
        if not rows:
            return 0.0, 0.0, None
        first = rows[0]
        progress = car.get("distance")
        if progress is None:
            return first[1], first[1], first[3:5]
        estimate_at = progress + first[0]
        if self.samples and not 0 <= estimate_at - self.samples[-1][0] < 30:
            self.samples.clear()
        if not self.samples or estimate_at - self.samples[-1][0] > 0.35:
            self.samples.append((estimate_at, first[1], first[3], first[4]))
        while len(self.samples) > 1 and self.samples[1][0] <= progress:
            self.samples.popleft()
        if len(self.samples) < 2 or self.samples[0][0] > progress:
            return first[1], first[1], first[3:5]

        def interpolate(at):
            before = self.samples[0]
            for after in self.samples:
                if before[0] < after[0] and at <= after[0]:
                    ratio = clip((at - before[0]) / (after[0] - before[0]), 0.0, 1.0)
                    return tuple(a + (b - a) * ratio for a, b in zip(before[1:], after[1:]))
                before = after
            return tuple(before[1:])

        current, left, right = interpolate(progress)
        preview, *_ = interpolate(progress + min(6.5, 0.085 * car["speed_mps"]))
        return current, preview, (left, right)

    def traffic(self, car, rows, rivals, target, wetness, grip, curvature):
        n, speed = car["n"], car["speed_mps"]
        passing_allowed = (PASS_ENABLED and rows and wetness < 0.50 and abs(curvature) < 0.003
                           and abs(car["heading_error"]) < 0.12
                           and all(abs(row[1]) < 0.0034 for row in rows[:4]))
        lane = 0.0
        width_left = min((row[3] for row in rows[:4]), default=0.0)
        width_right = min((row[4] for row in rows[:4]), default=0.0)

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
            options = (self.offset, -3.15, 3.15) if abs(self.offset) > 1.3 else (-3.15, 3.15)
            lane = next((value for value in options if lane_clear(value)), 0.0)
        if abs(lane) < 0.1 and not lane_clear(0.0) and abs(n) > 1.8 and rows:
            lane = clip(n, -width_right + 1.45, width_left - 1.45)
        self.offset += clip(lane - self.offset, -0.16, 0.16)

        # Limit closing speed while the current or intended line is still occupied.
        following_brake = max(2.3, 5.8 * grip)
        for rival in rivals:
            gap = rival["gap_m"]
            if not 0 < gap < 96:
                continue
            other_n = n + rival["dn"]
            in_lane = min(abs(rival["dn"]), abs(other_n - self.offset)) < 2.05
            if not in_lane:
                continue
            closing = max(0.0, speed - rival["speed_mps"])
            space = max(0.0, gap - 6.0 - 0.25 * closing)
            safe = math.sqrt(max(0.0, rival["speed_mps"])**2 + 2 * following_brake * space)
            if gap < 7.4:
                safe = min(safe, max(0.0, rival["speed_mps"] - (7.4 - gap)))
            target = min(target, safe)
        return target

    def pit(self, o, car, widths):
        if o["phase"] != "race":
            return False, None
        progress, wrapped = car.get("distance"), car.get("s")
        compound = car["compound"]
        in_track = not widths or -widths[1] <= car["n"] <= widths[0]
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
        if self.pit_target and car["pit_stops"] > self.stop_count:
            if compound == self.pit_target and compound not in self.compounds:
                return False, None
            self.pit_target = None
        if len(self.compounds) >= 2:
            self.pit_target = None
            return False, None
        lap = car["lap"]
        laps_left = o["laps_total"] - lap
        worn = max(car["tyre_wear"], default=0) > 0.84
        planned = not self.wet_race and lap >= min(DRY_PIT_LAP, o["laps_total"] - 2)
        if self.wet_race and not worn:
            self.pit_target = None
        if self.pit_target is None and (planned or (worn and car["pit_stops"] == 0)) and laps_left >= 2:
            allocation = (o.get("tyres") or {}).get("allocation")
            if allocation is None:
                allocation = ("soft", "medium", "hard")
            order = ("soft", "medium", "hard") if self.wet_race else ("medium", "hard", "soft")
            self.pit_target = next((key for key in order if key in allocation and
                                   (self.wet_race or key != compound and key not in self.compounds)), None)
            self.stop_count = car["pit_stops"]
        return self.pit_target is not None, self.pit_target

    def act(self, o):
        car = o["self"]
        if self.phase != o["phase"]:
            self.__init__()
            self.phase = o["phase"]
            self.fuel_at_start = car["fuel_kg"]
        wetness = clip(o["weather"]["track_wetness"], 0.0, 1.0)
        if self.phase == "race":
            self.wet_race |= wetness >= 0.5
        if car["pit_state"]:
            self.steer, self.offset = 0.0, 0.0
            self.samples.clear()
            self.last_on_track = None
            return {"throttle": 0.0, "brake": 0.0, "steer": 0.0, "ers_mode": 1,
                    "aero_mode": 0, "pit_request": False, "pit_compound": None}

        rows = o["preview"]["rows"]
        curve, ahead_curve, widths = self.geometry(car, rows)
        grip = tyre_grip(car, wetness)
        target = speed_envelope(car, rows, curve, widths, wetness, grip)
        rivals = [r for r in o["rivals"] if r["status"] == "racing" and abs(r["gap_m"]) < 125]
        target = self.traffic(car, rows, rivals, target, wetness, grip, curve)
        speed = car["speed_mps"]
        heading = car["heading_error"] + 0.35 * math.atan2(car.get("vy", 0.0), max(4.0, car.get("vx", speed)))
        yaw_error = car.get("yaw_rate", speed * curve) - speed * curve
        turn = steering_angle(ahead_curve, heading, car["n"] - self.offset, yaw_error)
        desired = clip(turn / 0.30, -1.0, 1.0)
        self.steer += clip(desired - self.steer, -0.14, 0.14)

        track_len = o.get("track_length_m") or 0
        progress = car.get("distance") or 0
        if self.phase == "race" and track_len and progress > 0.5 * track_len:
            remaining = max(0.0, track_len * o["laps_total"] - progress)
            burn = max(0.0, self.fuel_at_start - car["fuel_kg"]) / progress
            if 1.15 * burn * remaining > car["fuel_kg"]:
                target = min(target, 0.91 * speed + 1.5)
        error = target - speed
        self.dense_traffic |= sum(0 < r["gap_m"] < 125 for r in rivals) >= 3
        recovery = (abs(car["heading_error"]) > 0.12
                    or car.get("front_sliding") or car.get("rear_sliding"))
        near_edge = bool(widths) and min(widths[0] - car["n"], widths[1] + car["n"]) < 2.0
        cautious = (rivals or self.dense_traffic or recovery or near_edge
                    or self.pit_target or car["fuel_kg"] < 4.0)
        error += 0.20 if wetness < 0.5 and not cautious else 0.0
        response = 0.31 if cautious else 0.55
        throttle = clip(response * (error + 0.12), 0.0, 1.0) if error >= -0.12 else 0.0
        brake = clip(-0.20 * (error + 0.12), 0.0, 1.0)
        if car["fuel_kg"] < 4.0 or abs(car["heading_error"]) > 0.45:
            throttle = min(throttle, 0.60)
        body_slip = abs(math.atan2(car.get("vy", 0.0), max(4.0, abs(car.get("vx", speed)))))
        measured_instability = body_slip > 0.12 or car.get("vx", speed) < 0.0
        if (car.get("rear_sliding") or
                (car.get("front_sliding") and measured_instability)):
            throttle = min(throttle, 0.45)
        straight = bool(rows) and abs(curve) < 0.0025 and all(abs(r[1]) < 0.0028 for r in rows[:4])
        sliding = bool(car.get("front_sliding") or car.get("rear_sliding"))
        boost = (not sliding and straight and throttle > 0.67 and speed > 16 and car["ers_soc_mj"] > 0.72
                 and car.get("pu_temp_c", 85) < 112)
        aero = (not sliding and straight and wetness < 0.45 and brake < 0.05 and speed > 31
                and len(rows) >= 4 and all(len(r) > 5 and r[5] for r in rows[:4]))
        pit, compound = self.pit(o, car, widths)
        return {
            "throttle": throttle, "brake": brake, "steer": self.steer,
            "ers_mode": 2 if boost else 1, "aero_mode": int(aero),
            "pit_request": pit, "pit_compound": compound,
        }


_driver = Driver()


def init(context):
    global _driver
    _driver = Driver()


def act(observation):
    return _driver.act(observation)




