"""ZIP-bundle submission path for the AGX racing competition.

The platform's rules say a formal entry is a Python ZIP containing agent.py and
a complete design.json.  The legacy `POST /competitions/{cid}/submissions`
(source string) endpoint only creates the agent record; it never produces a
bundle, so `agents/{id}/bundles` stays empty and no version is ever created.

Real flow (discovered 2026-11-20):
    POST /python-submissions/agents/{aid}/bundles        raw ZIP, application/zip
    POST /python-submissions/bundles/{bid}/publish       -> python submission
    POST /python-submissions/competitions/{cid}/versions {submission_id}

Usage:
    python agx_bundle.py build            # write agx_bundle.zip, show members
    python agx_bundle.py upload           # upload the zip, print bundle id
    python agx_bundle.py bundles          # list my bundles
    python agx_bundle.py publish <bid> [comp_id]
    python agx_bundle.py version <submission_id>
"""

import io
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
import zipfile

import agx_client as agx

HERE = os.path.dirname(os.path.abspath(__file__))
# 2026-12-07: 提交账号改为 t27 / display_name "ea"（用户指定，旧号 Nugsu 停用）。
# 老号 id 2063d1e4-f506-48b8-bb91-0e928829d6a8 留作只读归档。
# 2026-12-07 22:30 用户定：**迭代继续在旧号 Nugsu**；新号 t27/ea 是小组冲分号，
# 只放"已证明最稳最好"的代码，不参与日常迭代。要往 t27 发，设 AGX_AID=0f27df2b-...
AID = os.environ.get("AGX_AID", "2063d1e4-f506-48b8-bb91-0e928829d6a8")
ZIP_PATH = os.path.join(HERE, "agx_bundle.zip")
AGENT = os.path.join(HERE, "agent.py")
DESIGN = os.path.join(HERE, "design.json")


# ---------------------------------------------------------------- 账号硬拦截
T27_AID = "0f27df2b-e7bd-4aa2-ad8e-2bab97ca95ea"   # 小组冲分号（冻结）
NUGSU_AID = "2063d1e4-f506-48b8-bb91-0e928829d6a8"  # 迭代号（日常提交）


def _guard_account():
    """Refuse to touch the scoring account unless explicitly allowed.

    2026-12-07: t27/ea is the group's scoring entry and must stay frozen. A
    silent mix-up would push experimental code into the account we are judged
    on, so this is a hard stop rather than a warning.
    """
    if AID == T27_AID and os.environ.get("AGX_ALLOW_T27") != "1":
        raise SystemExit(
            "REFUSED: AID 指向小组冲分号 t27/ea（冻结）。\n"
            "  日常迭代请用默认 AID（Nugsu）：不要在命令前设 AGX_AID。\n"
            "  确实要把已验证版本推给 t27 时：先人工确认，再以 AGX_ALLOW_T27=1 重跑。"
        )
    if AID not in (T27_AID, NUGSU_AID):
        raise SystemExit(f"REFUSED: 未知 AID {AID!r}，不是 Nugsu 也不是 t27。")


def build():
    """agent.py + design.json.

    design.json must keep the {"design": {...}} wrapper -- the validator reads
    `doc["design"]` and rejects a bare design object with fault_code
    student_init (bisected 2026-11-20 13:44: unwrapped == failed,
    wrapped == passed, same minimal agent).
    """
    with open(DESIGN, encoding="utf-8") as fh:
        doc = json.load(fh)
    with open(AGENT, encoding="utf-8") as fh:
        agent_src = fh.read()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("agent.py", agent_src)
        zf.writestr("design.json", json.dumps(doc, ensure_ascii=False, indent=2))
    data = buf.getvalue()
    with open(ZIP_PATH, "wb") as fh:
        fh.write(data)
    print("zip bytes:", len(data))
    print("members:", ["agent.py", "design.json"])
    return data


def raw_post(path, data, ctype):
    req = urllib.request.Request(
        f"{agx.BASE}/{path}",
        data=data,
        headers={
            "Content-Type": ctype,
            "X-CSRF-Token": agx.csrf(),
            "Idempotency-Key": "zip-" + uuid.uuid4().hex[:20],
        },
        method="POST",
    )
    op = agx.opener()
    try:
        resp = op.open(req)
        return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()
        try:
            return exc.code, json.loads(body)
        except ValueError:
            return exc.code, {"raw": body[:600]}


def upload():
    _guard_account()
    data = build()
    status, body = raw_post(f"python-submissions/agents/{AID}/bundles", data, "application/zip")
    print("upload:", status)
    print(json.dumps(body, ensure_ascii=False)[:1200])
    bid = body.get("id") or body.get("bundle_id") or body.get("submission_id")
    if bid:
        with open(os.path.join(HERE, ".agx_bundle_id"), "w", encoding="utf-8") as fh:
            fh.write(bid)
        print("bundle_id:", bid)
    return bid


def whoami():
    """Print which account this script would submit to, and what the API says."""
    import agx_client as _agx
    print("AID     :", AID, "(t27 组号)" if AID == T27_AID else "(Nugsu 迭代号)")
    try:
        op = _agx.opener()
        e = json.loads(op.open(urllib.request.Request(
            f"{_agx.BASE}/competitions/{_agx.CID}/entries?mine=true")).read().decode())["items"][0]
        print("entry   :", e["display_name"], "v" + str(e["version"]["number"]))
    except Exception as exc:  # noqa: BLE001
        print("entry   : <读取失败>", type(exc).__name__)
    finally:
        print("cookie  :", os.path.basename(_agx.COOKIES))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "whoami":
        whoami(); return
    op = agx.opener()
    if cmd == "build":
        build()
    elif cmd == "upload":
        upload()
    elif cmd == "bundles":
        s, b = agx.call(op, "GET", f"python-submissions/agents/{AID}/bundles")
        print(s, json.dumps(b, ensure_ascii=False)[:1500])
    elif cmd == "publish":
        _guard_account()
        bid = sys.argv[2]
        payload = {"competition_id": agx.CID}
        if len(sys.argv) > 3:
            payload["competition_id"] = sys.argv[3]
        s, b = agx.call(op, "POST", f"python-submissions/bundles/{bid}/publish", payload)
        print(s, json.dumps(b, ensure_ascii=False)[:1200])
    elif cmd == "version":
        payload = {"submission_id": sys.argv[2]}
        s, b = agx.call(op, "POST", f"python-submissions/competitions/{agx.CID}/versions", payload)
        print(s, json.dumps(b, ensure_ascii=False)[:1200])
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
