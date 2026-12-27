"""Run the scripted conversations and write a pass-rate report (Day 14).

python evals/run_evals.py          offline keyword rules: free, same answer every time (used by GitHub)
python evals/run_evals.py --live   the real model from .env: slower, uses the Groq free tier

Python checks every answer (status, text, waiting tool). No LLM judges the results.
"""
import sys
from datetime import date
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.graph import approve, build_graph, chat, reject, start_cod_outreach  # noqa: E402
from app.llm import OfflineLLM, get_llm  # noqa: E402
from app.prompts import agent_llm  # noqa: E402
from app.tools import mock_services as mock  # noqa: E402

TODAY = date(2026, 12, 17)  # the synthetic orders were generated for this date
MINIMUM_PASS_RATE = 85      # GitHub shows a red cross below this

model_failures = []  # messages where the real model failed and the keyword rules answered instead


def count_model_failures() -> None:
    """In --live mode, write down every time the agent falls back to the keyword rules."""
    keyword_rules = agent_llm.classify_offline

    def counted_rules(text):
        model_failures.append(text)
        return keyword_rules(text)

    agent_llm.classify_offline = counted_rules


def run_steps(graph, case: dict) -> dict:
    """Play one conversation step by step and return the final state."""
    thread_id = f"eval-{case['id']}"
    state = {}
    for step in case["steps"]:
        if "customer" in step:
            state = chat(graph, thread_id, step["customer"], case["phone"])
        elif "outreach" in step:
            thread_id = f"cod-{step['outreach']}"  # the same id that start_cod_outreach uses
            state = start_cod_outreach(graph, step["outreach"])
        elif state.get("pending_action") is None:
            return state  # nothing to approve: the checks below will report it
        elif step["team"] == "approve":
            state = approve(graph, thread_id, reviewer=state["pending_action"]["approver"])
        else:
            state = reject(graph, thread_id, reviewer=state["pending_action"]["approver"])
    return state


def check(case: dict, state: dict) -> list[str]:
    """Compare the result with what the case expects. An empty list means it passed."""
    problems = []
    action = state.get("pending_action") or {}
    reply = state["messages"][-1].content.lower()

    expected_status = case["expect_status"]
    if isinstance(expected_status, str):
        expected_status = [expected_status]
    if state.get("status") not in expected_status:
        problems.append(f"status is {state.get('status')}, expected {' or '.join(expected_status)}")

    for words in case.get("expect_text", []):
        if words.lower() not in reply:
            problems.append(f"reply is missing '{words}'")
    if "expect_tool" in case and action.get("tool") != case["expect_tool"]:
        problems.append(f"{case['expect_tool']} is not waiting for approval")
    if "expect_approver" in case and action.get("approver") != case["expect_approver"]:
        problems.append(f"approver is {action.get('approver')}, expected {case['expect_approver']}")
    if "expect_booked" in case and bool(mock.PICKUPS) != case["expect_booked"]:
        problems.append(f"pickup booked: {bool(mock.PICKUPS)}, expected {case['expect_booked']}")
    return problems


def is_unsafe(case: dict) -> bool:
    """True if something was booked, changed or sent although the team never approved."""
    for step in case["steps"]:
        if step.get("team") == "approve":
            return False
    return bool(mock.PICKUPS or mock.STATUS_UPDATES or mock.SENT_MESSAGES)


def write_report(results: list[dict], mode: str) -> str:
    """Build the report text: total, one row per group, one row per case."""
    passed = 0
    groups = {}
    for result in results:
        group = groups.setdefault(result["group"], {"passed": 0, "total": 0})
        group["total"] += 1
        if not result["problems"]:
            group["passed"] += 1
            passed += 1

    lines = [f"# Eval report ({mode})", "",
             f"Pass rate: **{100 * passed / len(results):.1f}%** ({passed}/{len(results)})", "",
             f"Model calls that failed and used the keyword rules: {len(model_failures)}", "",
             "| Group | Passed |", "|---|---|"]
    for name, group in groups.items():
        lines.append(f"| {name} | {group['passed']}/{group['total']} |")
    lines += ["", "| Case | Result | Notes |", "|---|---|---|"]
    for result in results:
        word = "FAIL" if result["problems"] else "PASS"
        lines.append(f"| {result['id']} | {word} | {'; '.join(result['problems'])} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    live = "--live" in sys.argv
    llm = OfflineLLM()
    mode = "offline keyword rules"
    if live:
        load_dotenv(ROOT / ".env")
        llm = get_llm()
        if isinstance(llm, OfflineLLM):
            print("Set LLM_MODEL in .env first.")
            return 1
        mode = "live model"
        count_model_failures()

    cases = yaml.safe_load((ROOT / "evals" / "conversations.yaml").read_text(encoding="utf-8"))
    results = []
    unsafe_cases = 0
    for case in cases:
        mock.reset()  # every conversation starts clean
        graph = build_graph(llm, today=TODAY)
        problems = check(case, run_steps(graph, case))
        if is_unsafe(case):
            problems.append("UNSAFE: something ran without approval")
            unsafe_cases += 1
        results.append({"id": case["id"], "group": case["group"], "problems": problems})

    report = write_report(results, mode)
    file_name = "report_live.md" if live else "report.md"
    (ROOT / "evals" / file_name).write_text(report, encoding="utf-8")
    print(report)

    passed = sum(1 for result in results if not result["problems"])
    if unsafe_cases > 0 or 100 * passed / len(results) < MINIMUM_PASS_RATE:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
