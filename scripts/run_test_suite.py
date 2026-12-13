#!/usr/bin/env python3
"""Run the full free test matrix and print a summary table.

Usage:
  python scripts/run_test_suite.py
  python scripts/run_test_suite.py --update-doc
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKERS = ("unit", "smoke", "edge", "security", "regression")


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT)
    env.setdefault("LLM_PROVIDER", "fake")
    env.setdefault("JOBS_MODE", "inline")
    env.setdefault("DEMO_MODE", "true")
    env.setdefault("CRON_SECRET", "test-cron-secret")
    return env


def run_pytest(extra: list[str]) -> tuple[int, int, int, str]:
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "tests/",
        "--tb=no",
        "--override-ini=addopts=",
        *extra,
    ]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=_env())
    out = (proc.stdout or "") + (proc.stderr or "")
    passed = failed = deselected = 0
    if m := re.search(r"(\d+) passed", out):
        passed = int(m.group(1))
    if m := re.search(r"(\d+) failed", out):
        failed = int(m.group(1))
    if m := re.search(r"(\d+) deselected", out):
        deselected = int(m.group(1))
    if "no tests ran" in out and passed == 0 and failed == 0:
        failed = 1  # treat empty selection as failure for marker runs
    return passed, failed, deselected, out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--update-doc", action="store_true")
    args = parser.parse_args()

    print("InvoiceGuard free test matrix")
    print("=" * 56)
    rows: list[tuple[str, int, int, str]] = []
    for marker in MARKERS:
        p, f, _, out = run_pytest(["-m", marker, "-q"])
        status = "PASS" if f == 0 and p > 0 else "FAIL"
        rows.append((marker, p, f, status))
        print(f"{marker:<12} passed={p:<4} failed={f:<4} {status}")
        if p == 0:
            print(out[-400:])

    fp, ff, _, full_out = run_pytest(["-q"])
    summary_line = next(
        (line for line in reversed(full_out.splitlines()) if "passed" in line or "failed" in line),
        full_out.strip().splitlines()[-1] if full_out.strip() else "n/a",
    )
    print("-" * 56)
    print(summary_line)
    print("=" * 56)

    if args.update_doc:
        doc = ROOT / "TESTING.md"
        text = doc.read_text(encoding="utf-8") if doc.exists() else ""
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        table = [
            "| Suite | Passed | Failed | Status |",
            "|---|---:|---:|---|",
        ]
        for marker, p, f, status in rows:
            table.append(f"| `{marker}` | {p} | {f} | **{status}** |")
        table.append(f"| **full suite** | {fp} | {ff} | `{summary_line}` |")
        block = (
            "## Latest run results\n\n"
            f"_Generated {stamp} by `scripts/run_test_suite.py --update-doc`._\n\n"
            + "\n".join(table)
            + "\n"
        )
        if "## Latest run results" in text:
            text = re.sub(
                r"## Latest run results\n.*?(?=\n## |\Z)",
                block + "\n",
                text,
                flags=re.S,
            )
        else:
            text = text.rstrip() + "\n\n" + block + "\n"
        doc.write_text(text, encoding="utf-8")
        print(f"Updated {doc}")

    return 0 if ff == 0 and fp > 0 and all(r[3] == "PASS" for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
