"""Small client for the AGX public API.

Credentials are NOT stored here. The session cookie lives in `.agx_cookies.txt`
and the CSRF token in `.agx_csrf.json`, both created by the email-code login.

Usage:
    python agx_client.py state            # registration, versions, round window
    python agx_client.py check            # admission status of the last submission
    python agx_client.py submit [notes]   # build source from design.json + agent.py
"""

import hashlib
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
CID = "1eb91364-950b-5725-aa4b-3501b16860ec"  # public racing competition
BASE = "https://agx.cool/api/v1"
COOKIES = os.path.join(HERE, ".agx_cookies.txt")
CSRF_FILE = os.path.join(HERE, ".agx_csrf.json")
LAST_SHA = os.path.join(HERE, ".agx_last_sha")


def opener():
    jar = http.cookiejar.MozillaCookieJar(COOKIES)
    jar.load(ignore_discard=True, ignore_expires=True)
    # 2026-11-26: Windows 注册表里配了 127.0.0.1:7890 代理，代理进程不在时 urllib
    # 会直接 ConnectionRefused（裸 socket 却能连通）。agx.cool 直连即可 → 显式禁用代理。
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(jar),
    )


def csrf():
    with open(CSRF_FILE, encoding="utf-8") as fh:
        return json.load(fh)["csrf"]


def call(op, method, path, payload=None, extra_headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json", "X-CSRF-Token": csrf()}
    headers.update(extra_headers or {})
    req = urllib.request.Request(f"{BASE}/{path}", data=data, headers=headers, method=method)
    try:
        resp = op.open(req)
        return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()
        try:
            return exc.code, json.loads(body)
        except ValueError:
            return exc.code, {"raw": body[:400]}


def build_source():
    with open(os.path.join(HERE, "design.json"), encoding="utf-8") as fh:
        design = json.load(fh)["design"]
    with open(os.path.join(HERE, "agent.py"), encoding="utf-8") as fh:
        body = fh.read()
    # The platform takes one source string; the official starter embeds the
    # design in the same file, so mirror that layout.
    header = "design = " + json.dumps(design, indent=4) + "\n\n"
    source = header + body
    with open(os.path.join(HERE, "agent_submit.py"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(source)
    return source


def state(op):
    _, mine = call(op, "GET", "me/competitions")
    comps = [c for c in mine.get("items", []) if c["competition"]["id"] == CID]
    print("registered:", bool(comps))
    if comps:
        c = comps[0]
        print("current_version:", c.get("current_version"))
        print("queue:", c.get("queue"))
        print("next_round:", c.get("next_round"))
        print("standing:", c.get("standing"))
    _, versions = call(op, "GET", f"me/competitions/{CID}/versions")
    print("versions:", len(versions.get("versions", [])))
    for v in versions.get("versions", [])[-3:]:
        print("  ", {k: v.get(k) for k in ("number", "status", "created_at", "notes")})
    _, job = call(op, "GET", "jobs?limit=5")
    racing = [j for j in job.get("items", []) if j.get("game_id") == "racing"]
    print("recent racing jobs:", len(racing))
    for j in racing[:5]:
        print("  ", j.get("status"), j.get("created_at"), j.get("mode"))


def submit(op, notes):
    source = build_source()
    sha = hashlib.sha256(source.encode()).hexdigest()
    print("source bytes:", len(source))
    print("sha256:", sha)
    status, body = call(op, "POST", f"competitions/{CID}/submissions",
                        {"source": source, "notes": notes},
                        {"Idempotency-Key": "sub-" + uuid.uuid4().hex[:16]})
    print("submit:", status)
    print(json.dumps(body, ensure_ascii=False)[:600])
    admission = body.get("admission") or {}
    sha = admission.get("source_sha256") or sha
    with open(LAST_SHA, "w", encoding="utf-8") as fh:
        fh.write(sha)
    quota = body.get("quota") or {}
    if quota:
        print("quota contest_daily:", quota.get("contest_daily"))
        print("quota owner_daily:", quota.get("owner_daily"))


def check(op):
    with open(LAST_SHA, encoding="utf-8") as fh:
        sha = fh.read().strip()
    for _ in range(20):
        status, body = call(op, "GET", f"competitions/{CID}/submission-check?source_sha256={sha}")
        state_ = body.get("status")
        print(time.strftime("%H:%M:%S"), state_, body.get("code") or "")
        if state_ not in ("unavailable", "checking"):
            print(json.dumps(body, ensure_ascii=False)[:800])
            return
        time.sleep(body.get("retry_after") or 10)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "state"
    op = opener()
    if cmd == "state":
        state(op)
    elif cmd == "submit":
        submit(op, sys.argv[2] if len(sys.argv) > 2 else "v3")
    elif cmd == "check":
        check(op)
    else:
        print(__doc__)
