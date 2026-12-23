"""Day 14: run the scripted conversations and write evals/report.md.

Run: python evals/run_evals.py
"""
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.graph import build_graph, chat  # noqa: E402

TODAY = date(2026, 12, 17)  # the synthetic orders were generated for this date


def check(case: dict, out: dict) -> list[str]:
    """Compare the graph's answer with what the case expects. An empty list means it passed."""
    problems = []
    reply = str(out["messages"][-1].content).lower()
    for word in case.get("expect_text", []):
        if word.lower() not in reply:
            problems.append(f"reply is missing '{word}'")

    expected_status = case.get("expect_status")
    if expected_status and out.get("status") != expected_status:
        problems.append(f"status is {out.get('status')}, expected {expected_status}")

    expected_tool = case.get("expect_pending")
    pending_action = out.get("pending_action") or {}
    if expected_tool and pending_action.get("tool") != expected_tool:
        problems.append(f"expected to wait for approval of {expected_tool}")
    return problems


def main() -> int:
    cases = yaml.safe_load((ROOT / "evals" / "conversations.yaml").read_text(encoding="utf-8"))
    graph = build_graph(today=TODAY)
    rows, passed = [], 0
    for case in cases:
        out = chat(graph, f"eval-{case['id']}", case["say"])
        problems = check(case, out)
        passed += not problems
        rows.append(f"| {case['id']} | {'PASS' if not problems else 'FAIL'} | {'; '.join(problems)} |")
    rate = round(100 * passed / max(len(cases), 1))
    report = "\n".join([f"# Eval report\n\nPass rate: **{rate}%** ({passed}/{len(cases)})\n", "| Case | Result | Notes |", "|---|---|---|", *rows, ""])
    (ROOT / "evals" / "report.md").write_text(report, encoding="utf-8")
    print(report)
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
