"""Import a fresh agx.cool session after a manual browser login.

The platform uses an email-OTP login, so an unattended agent cannot refresh the
session by itself. When `rsi_session` expires every authed call returns 401.
Paste the cookie (and, if you have it, the CSRF token) and this rewrites
`.agx_cookies.txt` / `.agx_csrf.json` in place.

Usage (from the agx_racing folder):
    python tools/import_session.py
    # then paste, e.g.:
    #   rsi_session=eyJhb...; rsi_device=github...
    # and the csrf value (hex string) or leave blank to keep the old one.

Where to get them (Chrome/Edge):
  1. Log in at https://agx.cool in the browser.
  2. F12 -> Network -> click any request to /api/v1/... -> Request Headers ->
     copy the whole `Cookie:` value.
  3. CSRF: Application -> Cookies -> agx.cool -> look for `rsi_csrf`;
     if absent, find any POST request and copy its `x-csrf-token` header.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import http.cookiejar

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COOKIE_PATH = os.path.join(HERE, ".agx_cookies.txt")
CSRF_PATH = os.path.join(HERE, ".agx_csrf.json")
BASE = "https://agx.cool/api/v1"


def parse_cookie_header(raw):
    pairs = []
    for part in raw.replace("\n", ";").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, value = part.split("=", 1)
        name, value = name.strip(), value.strip().strip('"')
        if name and value:
            pairs.append((name, value))
    return pairs


def load_existing():
    out = {}
    if os.path.exists(COOKIE_PATH):
        for line in open(COOKIE_PATH, encoding="utf-8"):
            if line.startswith("#") or not line.strip():
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) >= 7:
                out[f[5]] = (f[6], float(f[4]))
    return out


def main():
    print("Paste the Cookie header from a logged-in browser, then press Enter:")
    raw = sys.stdin.readline().strip()
    if not raw:
        print("no input, aborted")
        return 1
    pairs = parse_cookie_header(raw)
    if not pairs:
        print("could not parse any name=value pair, aborted")
        return 1

    old = load_existing()
    now = time.time()
    a_year = now + 365 * 24 * 3600
    cookies = {}
    # keep a still-valid device cookie if it was not pasted
    for name, (value, exp) in old.items():
        if name not in dict(pairs) and exp > now:
            cookies[name] = (value, exp)
    for name, value in pairs:
        cookies[name] = (value, a_year if name == "rsi_session" else a_year)

    with open(COOKIE_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Netscape HTTP Cookie File\n")
        fh.write("# http://curl.haxx.se/rfc/cookie_spec.html\n")
        fh.write("# This is a generated file!  Do not edit.\n\n")
        for name, (value, exp) in cookies.items():
            fh.write(f"agx.cool\tFALSE\t/\tTRUE\t{int(exp)}\t{name}\t{value}\n")

    print("Paste the CSRF token (blank = keep the existing one):")
    csrf = sys.stdin.readline().strip()
    if csrf:
        json.dump({"csrf": csrf}, open(CSRF_PATH, "w", encoding="utf-8"))
    elif os.path.exists(CSRF_PATH):
        csrf = json.load(open(CSRF_PATH, encoding="utf-8")).get("csrf", "")
    print(f"wrote {len(cookies)} cookies -> {COOKIE_PATH}")
    print(f"csrf {'updated' if csrf else 'MISSING'}")

    # validate the session with an authed GET (no quota cost)
    cj = http.cookiejar.MozillaCookieJar(COOKIE_PATH)
    cj.load(ignore_discard=True, ignore_expires=True)
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    try:
        with opener.open(urllib.request.Request(f"{BASE}/me/competitions"), timeout=30) as r:
            data = json.loads(r.read().decode())
        n = len(data.get("items", []))
        print(f"OK: /me/competitions 200, {n} competitions -> session is valid")
        return 0
    except urllib.error.HTTPError as e:
        print(f"FAIL: /me/competitions -> {e.code} (session still not valid)")
        return 2
    except Exception as e:
        print(f"FAIL: {type(e).__name__}: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
