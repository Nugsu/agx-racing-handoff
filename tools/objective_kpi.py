"""Objective per-match KPI, independent of rank/rating.

The user's point: rank and rating are contaminated by opponents and by how many
cars show up. The car's own speed on a fixed track is the honest measure.

For every match we record:
  - qualifying lap time of every seat  (single car, clean air, deterministic to
    +-0.02 s on this platform), from the `qualifying_lap` event
  - valid flag + reason (off_track / ...)
  - track id + length, and the track wetness at the moment of our lap
  - our ratio vs the field median of that same session  (primary metric)
  - our ratio vs the pole of that same session          (secondary)
  - race finish position from `finished` events         (outcome, not speed)

Because the denominator is the same session, weather and track cancel out.

Usage:
    python tools/objective_kpi.py --build          # fetch + cache (slow, ~5 min)
    python tools/objective_kpi.py --report         # per-version aggregate
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import agx_client as agx  # noqa: E402
import agx_replay as R  # noqa: E402
import urllib.request  # noqa: E402

CID = "1eb91364-950b-5725-aa4b-3501b16860ec"
# 2026-12-07: 提交账号由 Nugsu 换成 t27（display_name "ea"）。历史缓存按账号分开存，
# Nugsu 的 203 场保留为归档（同一份代码血统，纪录可直接沿用）。
ME = os.environ.get("AGX_ME", "Nugsu")  # 迭代号；t27/ea 用 AGX_ME=ea
CACHE = os.path.join(HERE, f"objective_kpi_{ME}.json")


def api(path):
    return json.loads(agx.opener().open(urllib.request.Request(f"{agx.BASE}/{path}")).read().decode())


def my_matches():
    """Page deep enough to reach 2026-11-20. `mine=true` does NOT filter on this
    platform (verified again 2026-12-02: identical spans with and without it), so
    we scan the global list and keep only matches where Nugsu appears."""
    seen = {}
    for off in range(0, 7000, 100):
        d = api(f"matches?game_id=racing&limit=100&offset={off}")
        items = d.get("items", [])
        if not items:
            break
        oldest = items[-1]["created_at"]
        for m in items:
            for p in m.get("participants", []):
                if p.get("display_name") == ME:
                    seen[m["id"]] = {"t": m["created_at"], "seat": p["seat"],
                                     "cars": len(m["participants"])}
        if off % 500 == 0:
            print(f"  page {off:>5} oldest {oldest[:16]} kept {len(seen)}", flush=True)
        if oldest < "2026-11-20T00:00":
            break
    return seen


def version_map():
    m = [x for x in api("me/competitions")["items"] if x["competition"]["id"] == CID][0]
    return {h["job_id"]: (h.get("version_number"), h.get("rating")) for h in m.get("score_history", [])}


def wetness_at(weather, t):
    """(current, peak-so-far) track wetness up to time t.

    A qualifying lap takes 90-170 s and the track keeps drying/wetting during it,
    so the instantaneous value is not enough to label a lap "dry". We also return
    the maximum seen so far, which is what decides whether a lap is comparable to
    a genuinely dry reference.
    """
    cur = None
    peak = 0.0
    for wt, w in weather:
        if wt <= t:
            cur = w
            peak = max(peak, w or 0.0)
        else:
            break
    return cur, peak


def analyse(mid, seat):
    meta, ev = R.load(mid)
    track = meta["track"]
    q = {}
    finishes = {}
    weather = []
    incident = 0
    for e in ev:
        k = e["kind"]
        if k == "qualifying_lap":
            s = e["seats"][0]
            p = e["payload"]
            lt = p.get("lap_time_s")
            if lt is None or not p.get("valid"):
                q.setdefault(s, {"valid": False, "t": None, "reason": p.get("reason"), "time": e["time"]})
            else:
                prev = q.get(s)
                if prev is None or not prev["valid"] or lt < prev["t"]:
                    q[s] = {"valid": True, "t": lt, "reason": None, "time": e["time"]}
        elif k == "finished":
            finishes[e["seats"][0]] = e["payload"].get("position")
        elif k == "weather_change":
            weather.append((e["time"], e["payload"].get("track_wetness")))
        elif k == "incident":
            incident += 1
    weather.sort(key=lambda x: x[0])

    vals = sorted(v["t"] for v in q.values() if v["valid"] and v["t"])
    mine = q.get(seat)
    row = {
        "match": mid,
        "track": track["id"],
        "length_m": round(track.get("length_m", 0.0), 1),
        "cars": len(q),
        "incident": incident,
        "q_valid": bool(mine and mine["valid"]),
        "q_reason": (mine or {}).get("reason"),
        "q_time": (mine or {}).get("t"),
        "pole": vals[0] if vals else None,
        "median": vals[len(vals) // 2] if vals else None,
        "field": [round(v, 3) for v in vals],
        "wetness": wetness_at(weather, (mine or {}).get("time") or 0.0)[0],
        "wet_peak": wetness_at(weather, (mine or {}).get("time") or 0.0)[1],
        "finish": finishes.get(seat),
        "finished_cars": len(finishes),
    }
    if row["q_valid"] and row["median"]:
        row["r_med"] = round(row["q_time"] / row["median"], 4)
        row["r_pole"] = round(row["q_time"] / row["pole"], 4)
    return row


def build(update=False):
    """--build = full rebuild; --update = only matches newer than the cache."""
    cached = []
    if update and os.path.exists(CACHE):
        cached = json.load(open(CACHE))
    done = {r["match"] for r in cached if "error" not in r}
    mine = my_matches()
    vers = version_map()
    todo = [m for m in mine if m in vers and m not in done]
    print(f"matches {len(mine)} / versions {len(vers)} / cached {len(done)} / new {len(todo)}", flush=True)

    def work(mid):
        try:
            row = analyse(mid, mine[mid]["seat"])
        except Exception as exc:  # noqa: BLE001
            return {"match": mid, "error": f"{type(exc).__name__}: {exc}"}
        row["utc"] = mine[mid]["t"]
        row["version"] = vers[mid][0]
        row["rating_after"] = vers[mid][1]
        return row

    out = list(cached)
    with ThreadPoolExecutor(max_workers=8) as pool:
        for i, row in enumerate(pool.map(work, todo), 1):
            out = [r for r in out if r["match"] != row["match"]]
            out.append(row)
            if i % 20 == 0:
                print(f"  {i}/{len(todo)}", flush=True)
    out.sort(key=lambda r: r.get("utc") or "")
    json.dump(out, open(CACHE, "w"), indent=1)
    bad = [r for r in out if r.get("error")]
    print(f"cached {len(out)} rows, errors {len(bad)}")
    for r in bad[:5]:
        print("  ", r["match"][:8], r["error"][:90])


def report(track=None):
    rows = json.load(open(CACHE))
    rows = [r for r in rows if "error" not in r]
    if track:
        rows = [r for r in rows if r["track"] == track]
    print(f"n={len(rows)}  matches (track filter: {track or 'all'})")

    # ---- per version ----
    from collections import defaultdict
    agg = defaultdict(list)
    for r in rows:
        agg[r["version"]].append(r)
    print(f"\n{'ver':>4} {'n':>3} {'valid':>6} {'med_r_med':>10} {'best_r':>7} {'worst_r':>8} {'drivers':>7}")
    for v in sorted(agg, key=lambda x: (x is None, x)):
        rs = agg[v]
        ok = [r["r_med"] for r in rs if r.get("r_med")]
        ok.sort()
        valid = f"{len(ok)}/{len(rs)}"
        if ok:
            med = ok[len(ok) // 2]
            print(f"{str(v):>4} {len(rs):>3} {valid:>6} {med:>10.4f} {ok[0]:>7.4f} {ok[-1]:>8.4f} "
                  f"{med - 1.0:>+7.3f}")
        else:
            print(f"{str(v):>4} {len(rs):>3} {valid:>6} {'-':>10}")

    # ---- per track, wet vs dry, best few versions ----
    print(f"\n{'track':<10} {'wet':<5} {'n':>3} {'median r_med':>13}")
    grp = defaultdict(list)
    for r in rows:
        if not r.get("r_med"):
            continue
        w = round((r.get("wetness") or 0.0) * 4) / 4  # 0, .25, .5, .75, 1
        grp[(r["track"], w)].append(r["r_med"])
    for k in sorted(grp):
        a = sorted(grp[k])
        print(f"{k[0]:<10} {k[1]:<5.2f} {len(a):>3} {a[len(a) // 2]:>13.4f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--track", default=None)
    a = ap.parse_args()
    if a.build:
        build(update=False)
    if a.update:
        build(update=True)
    if a.report or not (a.build or a.update):
        report(a.track)
