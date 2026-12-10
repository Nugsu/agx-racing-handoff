"""Check whether a hand-off .md carries enough to reproduce the work.

A prose report cannot be reproduced: lap times repeat to +-0.02 s, but only if
the code is byte-identical. This script enforces the minimum contract from
HANDOFF_TEMPLATE.md and, when the returned agent.py is available, compares the
sha256 it claims against the file we actually received.

Usage:
    python tools/check_handoff.py HANDOFF.md
    python tools/check_handoff.py HANDOFF.md --agent path/to/agent.py --selftest
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

REQUIRED = {
    "基线": ("基线",),
    "改动": ("改动",),
    "测量": ("测量",),
    "判定": ("判定",),
    "回滚": ("回滚",),
    "未决": ("未决", "坑"),
}
SHA_RE = re.compile(r"\b([0-9a-f]{64})\b")
EDGE_RE = re.compile(r"(→|->|\u2192)")


def sections(text):
    return [m.group(1).strip() for m in re.finditer(r"^#{1,4}\s*(.+)$", text, re.M)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("md")
    ap.add_argument("--agent", default=None, help="returned agent.py to verify")
    ap.add_argument("--selftest", action="store_true", help="run the 14 checks on it")
    a = ap.parse_args()

    text = open(a.md, encoding="utf-8").read()
    heads = sections(text)
    problems = []

    print("== 1. 必需章节 ==")
    for label, keys in REQUIRED.items():
        hit = any(any(k in h for k in keys) for h in heads)
        print(f"  [{'ok' if hit else 'MISSING'}] {label}")
        if not hit:
            problems.append(f"缺章节：{label}")

    print("== 2. 可核验的哈希 ==")
    shas = SHA_RE.findall(text)
    print(f"  文中 sha256 数量：{len(shas)}")
    if not shas:
        problems.append("完全没有任何 sha256，无法确认基线")

    print("== 3. 改动是否逐字 ==")
    amends = [h for h in heads if "改动" in h]
    good = sum(1 for line in text.splitlines() if EDGE_RE.search(line) and ("=" in line or "->" in line))
    print(f"  带「前 → 后」的改动行：{good}")
    if amends and good == 0:
        problems.append("改动段没有任何「前 → 后」的字面值")

    print("== 4. 测量是否带口径 ==")
    has_dry = "wet_peak" in text or "真干" in text
    has_wet = "湿度" in text or "wet" in text.lower()
    print(f"  干湿口径：{'有' if has_dry or has_wet else '无'}")
    if not (has_dry or has_wet):
        problems.append("测量没有写湿度口径，无法判断变快是否来自天气")

    if a.agent:
        print("== 5. 收到的 agent.py ==")
        local = hashlib.sha256(open(a.agent, "rb").read()).hexdigest()
        print(f"  文件 sha256 : {local}")
        match = local in shas
        print(f"  与文中一致  : {'是' if match else '否'}")
        if not match:
            problems.append("agent.py 的 sha256 与文中记录不一致（不是同一份文件）")
        if a.selftest:
            tmp = tempfile.mkdtemp()
            try:
                shutil.copy(a.agent, os.path.join(tmp, "agent.py"))
                d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "design.json")
                if os.path.exists(d):
                    shutil.copy(d, os.path.join(tmp, "design.json"))
                base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                for extra in ("selftest.py", "agent_v1_baseline.py"):
                    src = os.path.join(base, extra)
                    if os.path.exists(src):
                        shutil.copy(src, os.path.join(tmp, extra))
                r = subprocess.run([sys.executable, os.path.join(tmp, "selftest.py")],
                                   capture_output=True, text=True, cwd=tmp)
                ok = "ALL CHECKS PASSED" in r.stdout
                print(f"  selftest    : {'通过' if ok else '失败'}")
                if not ok:
                    problems.append("selftest 未通过")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    print("\n== 结论 ==")
    if problems:
        print("  ❌ 不能可靠复现，缺：")
        for p in problems:
            print("     -", p)
        print("  → 把 HANDOFF_TEMPLATE.md 发回去让对方补齐，尤其要 agent.py 本体或它的 sha256。")
        return 1
    print("  ✅ 信息足够：可以按基线 + 逐字改动复现，并用同样口径验收。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
