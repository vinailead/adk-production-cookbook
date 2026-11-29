"""CI release-gate CLI runner for Recipe 10 ($0 API spend in mock mode)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from r10_eval_gate.evaluator import PreProductionEvalRunner


async def _run(min_pass_rate: float, categories: list[str] | None, as_json: bool) -> int:
    runner = PreProductionEvalRunner()
    report = await runner.run_suite(categories=categories, min_pass_rate=min_pass_rate)
    if as_json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(
            f"ADK Eval CI Release Gate [{report.run_id}]: {report.gate_verdict} "
            f"({report.passed}/{report.total} passed, critical_failures={report.critical_failures}, "
            f"pass_rate={report.pass_rate:.1%})"
        )
        for r in report.results:
            mark = "PASS" if r.passed else "FAIL"
            print(f"  [{mark}] {r.scenario_id} ({r.category}, {r.latency_ms:.1f}ms, provider={r.provider_used})")
    return 0 if report.gate_verdict == "PASS" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Run CloudPulse ADK pre-production CI release gate.")
    parser.add_argument("--min-pass-rate", type=float, default=1.0)
    parser.add_argument("--category", action="append", default=None)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    return asyncio.run(_run(args.min_pass_rate, args.category, args.as_json))


if __name__ == "__main__":
    sys.exit(main())
