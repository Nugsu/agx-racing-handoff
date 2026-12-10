"""Extract race telemetry from an AGX racing replay.

The recording is split into three streams: `public_static` (track, car designs,
phases), `public_events` (qualifying laps, pits, finishes, incidents) and
`public_frames` (24 Hz telemetry, ~350 MB — avoid unless needed).

Usage:
    python agx_replay.py <match_id> [--mine SEAT]
"""

import json
import os
import sys
import urllib.error
import urllib.request

import agx_client as agx

HERE = os.path.dirname(os.path.abspath(__file__))


def _get(url):
    op = agx.opener()
    return op.open(urllib.request.Request(url)).read().decode()


def load(match_id):
    base = f"{agx.BASE}/python-submissions/recordings/{match_id}/replay"
    static_lines = [l for l in _get(f"{base}/streams/public_static/chunks/0").splitlines() if l.strip()]
    objs = [json.loads(l.rstrip(",")) for l in static_lines]
    meta = objs[-1]["metadata"]
    # Read every chunk. The stream is usually 4 blocks (~17k events); stopping at
    # chunk 1 silently truncates the race and once made a 9-finisher race look
    # like "nobody finished". Stop only on the first 404/410 past the last chunk.
    events = []
    for chunk in range(16):
        try:
            raw = _get(f"{base}/streams/public_events/chunks/{chunk}")
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410):
                break
            raise
        if not raw.strip():
            break
        for line in raw.splitlines():
            line = line.strip()
            if line.startswith('{"game_id"'):
                try:
                    events.append(json.loads(line))
                except ValueError:
                    pass
    return meta, events


def summarize(match_id, mine=None):
    meta, events = load(match_id)
    track = meta["track"]
    cars = {c["seat"]: c for c in meta["cars"]}
    # Some qualifying_lap events carry lap_time_s=None (out-laps / aborted laps).
    # Keep each seat's fastest valid lap instead of the last one seen.
    quali = {}
    for e in events:
        if e["kind"] != "qualifying_lap":
            continue
        seat, lt = e["seats"][0], e["payload"].get("lap_time_s")
        if lt is None:
            continue
        if seat not in quali or lt < quali[seat]["lap_time_s"]:
            quali[seat] = e["payload"]
    finish = {e["seats"][0]: e["payload"] for e in events if e["kind"] == "finished"}
    dsq = {e["seats"][0]: e["payload"] for e in events if e["kind"] == "disqualified"}
    grid = next((e["payload"]["order"] for e in events if e["kind"] == "grid"), [])
    pits_in = {e["seats"][0]: e["time"] for e in events if e["kind"] == "pit_entry"}
    pits_out = {e["seats"][0]: (e["time"], e["payload"]) for e in events if e["kind"] == "pit_exit"}

    print(f"track: {track['id']}  {track['length_m']:.0f} m   cars: {len(cars)}")
    print(f"conditions: {meta['forecast']['condition']}  wetness {meta['forecast']['track_wetness']}")
    pole = min(v["lap_time_s"] for v in quali.values()) if quali else None
    print(f"\n{'seat':>4} {'quali':>8} {'gap':>7} {'fuel':>5} {'ballast':>7} {'grid':>5} {'pos':>4} {'total':>8} {'pit_in':>7} {'pit_loss':>8}")
    for seat in sorted(cars):
        q = quali.get(seat, {})
        f = finish.get(seat, {})
        d = cars[seat]["design_summary"]
        gap = (q.get("lap_time_s", 0) - pole) if pole and q else None
        pin = pits_in.get(seat)
        pout = pits_out.get(seat)
        loss = (pout[1]["pit_elapsed_s"] if pout else None)
        mark = " <== ours" if seat == mine else ""
        print(f"{seat:>4} {q.get('lap_time_s', float('nan')):>8.2f} "
              f"{(f'+{gap:.2f}' if gap is not None else '-'):>7} "
              f"{d['fuel_load_kg']:>5.0f} {d['ballast_kg']:>7.0f} "
              f"{(grid.index(seat)+1 if seat in grid else '-'):>5} "
              f"{f.get('position','-'):>4} {f.get('total_time_s', float('nan')):>8.3f} "
              f"{(f'{pin:.0f}' if pin else '-'):>7} {(f'{loss:.1f}' if loss else '-'):>8}{mark}")
    if dsq:
        for seat, p in dsq.items():
            print(f"DSQ seat {seat}: {p.get('reason')}")

    kinds = {}
    for e in events:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    print(f"\nevents: {len(events)}  " +
          " ".join(f"{k}={v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])))

    incidents = [(e["time"], e["seats"], e["payload"]) for e in events if e["kind"] == "incident"]
    if incidents:
        print("\nincidents:")
        for t, seats, p in incidents:
            print(f"  {t:8.2f}s seats={seats} {json.dumps(p, ensure_ascii=False)[:110]}")
    return meta, events


if __name__ == "__main__":
    mid = sys.argv[1]
    seat = None
    if "--mine" in sys.argv:
        seat = int(sys.argv[sys.argv.index("--mine") + 1])
    summarize(mid, seat)
