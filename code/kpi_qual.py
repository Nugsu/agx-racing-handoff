"""KPI extractor for the qualifying flying lap (single-car clean air).

Usage:
    python kpi_qual.py <match_id> <seat> [<t_from> <t_to>]

If the time window is omitted it is derived from the seat's qualifying_lap
event and the lap time in that event.
"""

import json
import sys

import agx_client as agx
import agx_replay as R

# Measured on 65968318: ch230 -> t 1287.5, ch340 -> t 1878.7 => 5.375 s per chunk.
# The old 5.75 under-fetched ~10 chunks (53 s) on a 173 s lap, so the window was
# silently truncated at s=4787/6999 and every KPI was computed on a partial lap.
SEC_PER_CHUNK = 5.375


def frames(t_from, t_to, mid):
    base = f"{agx.BASE}/python-submissions/recordings/{mid}/replay/streams/public_frames/chunks"
    c0 = max(0, int((t_from - 1.0) / SEC_PER_CHUNK) - 2)
    c1 = int((t_to + 1.0) / SEC_PER_CHUNK) + 3
    out = []
    for ch in range(c0, c1 + 1):
        raw = R._get(f"{base}/{ch}")
        for line in raw.splitlines():
            line = line.strip().rstrip(",")
            if not line.startswith('{"game_id"'):
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if t_from <= o["time"] <= t_to:
                out.append(o)
    out.sort(key=lambda o: o["time"])
    return out


def pct(vals, q):
    if not vals:
        return float("nan")
    s = sorted(vals)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return s[i]


def kpi(mid, seat, t_from=None, t_to=None):
    if t_from is None:
        meta, events = R.load(mid)
        lap, end = None, None
        for e in events:
            if e.get("kind") == "qualifying_lap" and seat in (e.get("seats") or []):
                p = e.get("payload") or {}
                # Prefer the event payload: meta["cars"][i]["qualifying_lap_time_s"]
                # is null on some tracks and silently fell back to a 100 s window,
                # which measured only the tail of a 166 s lap (2026-11-21 a1fa08a3).
                if p.get("lap_time_s"):
                    lap, end = p["lap_time_s"], e["time"]
                elif end is None:
                    end = e["time"]
        for c in meta["cars"]:
            if c["seat"] == seat and lap is None:
                lap = c.get("qualifying_lap_time_s") or c.get("quali_s")
        if end is None:
            raise SystemExit("no qualifying_lap event for seat")
        t_to = end
        t_from = end - (lap if lap else 100.0)
    fr = frames(t_from, t_to, mid)
    rows = []
    for o in fr:
        for c in o["cars"]:
            if c["seat"] == seat:
                rows.append(c)
    if not rows:
        raise SystemExit("no frames for seat in window")
    glat = [abs(c["g_lat"]) for c in rows]
    brake_share = sum(1 for c in rows if c["brake"] > 0.0) / len(rows)
    full = sum(1 for c in rows if c["throttle"] > 0.95) / len(rows)
    vmax = max(c["speed_mps"] for c in rows)
    vmean = sum(c["speed_mps"] for c in rows) / len(rows)
    return {
        "frames": len(rows),
        "window": (round(t_from, 1), round(t_to, 1)),
        "g_lat_p90": round(pct(glat, 0.90), 3),
        "g_lat_max": round(max(glat), 3),
        "brake_share": round(brake_share, 4),
        "full_thr_share": round(full, 4),
        "v_max": round(vmax, 2),
        "v_mean": round(vmean, 2),
        "thr_mean": round(sum(c["throttle"] for c in rows) / len(rows), 3),
        "brake_mean": round(sum(c["brake"] for c in rows) / len(rows), 3),
    }


if __name__ == "__main__":
    mid, seat = sys.argv[1], int(sys.argv[2])
    if len(sys.argv) > 4:
        print(json.dumps(kpi(mid, seat, float(sys.argv[3]), float(sys.argv[4])), indent=1))
    else:
        print(json.dumps(kpi(mid, seat), indent=1))
