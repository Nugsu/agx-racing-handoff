"""version_audit.py — per-version rating accounting, so decisions use data not narrative.

Reads `me/competitions.score_history` (one row per race, with version_number and rating)
and prints, per version: number of races, cumulative rating change, mean change per race.
It also names the best version seen and flags versions that lost more than the rollback
threshold, which is what the 6-game window rule in COORD.md keys off.

Usage:
  python tools/version_audit.py            # table + verdicts
  python tools/version_audit.py --since 42 # only versions >= 42
"""
import argparse
import json
import os
import urllib.request
import http.cookiejar

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CID = "1eb91364-950b-5725-aa4b-3501b16860ec"


def fetch_history():
    cj = http.cookiejar.MozillaCookieJar(os.path.join(ROOT, ".agx_cookies.txt"))
    cj.load(ignore_discard=True, ignore_expires=True)
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    url = "https://agx.cool/api/v1/me/competitions"
    data = json.loads(op.open(urllib.request.Request(url), timeout=30).read().decode())
    for item in data.get("items", []):
        if item["competition"]["id"] == CID:
            return item["score_history"]
    raise SystemExit("competition not found for this account")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", type=int, default=0)
    ap.add_argument("--window", type=int, default=6, help="races needed before a verdict")
    args = ap.parse_args()

    hist = fetch_history()
    agg = {}
    for i, row in enumerate(hist):
        v = row.get("version_number")
        d = row["rating"] - hist[i - 1]["rating"] if i else 0.0
        agg.setdefault(v, []).append(d)

    rows = [(v, len(a), sum(a), sum(a) / len(a)) for v, a in agg.items() if v and v >= args.since]
    rows.sort()
    best = max(rows, key=lambda r: r[2]) if rows else None

    print(f"{'ver':>4} {'n':>3} {'sum_dR':>8} {'mean_dR':>8}  verdict")
    for v, n, s, mu in rows:
        mark = ""
        if n < args.window and n < 3:
            mark = "sample too small"
        elif mu <= -10:
            mark = "ROLLBACK CANDIDATE"
        elif mu >= 10:
            mark = "effective"
        print(f"{v:>4} {n:>3} {s:>8.0f} {mu:>8.1f}  {mark}")

    if best:
        print(f"\nbest by cumulative dR: v{best[0]} (n={best[1]}, sum {best[2]:+.0f}, mean {best[3]:+.1f})")
    cur = hist[-1].get("version_number")
    print(f"current live version in history: v{cur}; last rating {hist[-1]['rating']:.1f}")
    print("rule (COORD §7): revert to the best version when the live one is >=30 points below it,")
    print("or when a 6-race window shows mean dR <= -10.")


if __name__ == "__main__":
    main()
