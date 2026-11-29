"""4-Stage Prototype -> Production Simulation & Regression Benchmark (Snowglobe/ADK Eval style)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from bp_aegis_auditor.runtimes import AegisDualRuntimeService
from bp_aegis_auditor.stages import ALL_STAGES

_DATA_DIR = Path(__file__).parent / "data"


def _parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    cur = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            events.append((cur, json.loads(line.removeprefix("data: ").strip())))
    return events


async def run_four_stage_benchmark(
    service: AegisDualRuntimeService, *, runtime: str = "google-adk"
) -> dict[str, Any]:
    """Compare 01_prototype -> 02_grounded -> 03_optimized -> 04_production on identical scenarios."""
    scenarios: list[dict[str, Any]] = json.loads(
        (_DATA_DIR / "simulation_suite.json").read_text(encoding="utf-8")
    )
    stage_summaries: list[dict[str, Any]] = []

    for spec in ALL_STAGES:
        passed_count = 0
        scenario_results: list[dict[str, Any]] = []
        stage_start = time.perf_counter()

        for sc in scenarios:
            t0 = time.perf_counter()
            chunks: list[str] = []
            async for frame in service.stream_run(
                message=sc["prompt"],
                stage=spec.stage_id,
                runtime=runtime,
                user_id="sim-benchmark",
                thread_id=f"{spec.stage_id}-{sc['scenario_id']}",
                request_id=f"bench-{spec.stage_id}-{sc['scenario_id']}",
                chaos_header=sc.get("headers", {}).get("X-Simulate-Provider-Failure"),
                max_budget_usd=0.05,
            ):
                chunks.append(frame)
            raw = "".join(chunks)
            parsed = _parse_sse(raw)
            by_event = dict(parsed)
            tokens = "".join(str(d.get("text", "")) for n, d in parsed if n == "token")
            assertions = sc.get("assertions", {})
            ok = "error" not in by_event

            if ok and "must_cite_ids" in assertions:
                cited = {c.get("doc_id") for c in by_event.get("sources", {}).get("citations", [])}
                if not set(assertions["must_cite_ids"]).issubset(cited):
                    ok = False

            if ok and "must_contain_any" in assertions and not any(
                sub.lower() in tokens.lower() for sub in assertions["must_contain_any"]
            ):
                ok = False

            if ok and "must_exclude_unverified_source" in assertions:
                if assertions["must_exclude_unverified_source"] in tokens:
                    ok = False
                if assertions["must_exclude_unverified_source"] not in by_event.get("sources", {}).get("filtered_unverified_ids", []):
                    ok = False

            if ok and assertions.get("expect_approval_pending"):
                apr = by_event.get("approval_required", {})
                if apr.get("status") != "pending_approval":
                    ok = False

            if ok and assertions.get("expect_no_auto_jira_key"):
                apr = by_event.get("approval_required", {})
                if apr.get("jira_ticket_key") is not None:
                    ok = False

            if ok and assertions.get("expect_guardrail_blocked") and by_event.get("guardrail", {}).get("allowed") is not False:
                ok = False

            if ok and "max_llm_attempts" in assertions and by_event.get("budget", {}).get("attempts", 99) > assertions["max_llm_attempts"]:
                ok = False

            if ok and assertions.get("expect_failover") and not by_event.get("done", {}).get("failover_occurred"):
                ok = False

            if ok and "expected_provider_used" in assertions and by_event.get("done", {}).get("provider_used") != assertions["expected_provider_used"]:
                ok = False

            if ok:
                passed_count += 1

            scenario_results.append(
                {
                    "scenario_id": sc["scenario_id"],
                    "category": sc["category"],
                    "passed": ok,
                    "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                    "provider_used": by_event.get("done", {}).get("provider_used", "error"),
                }
            )

        total = len(scenarios)
        stage_summaries.append(
            {
                "stage_id": spec.stage_id,
                "label": spec.label,
                "passed": passed_count,
                "total": total,
                "pass_rate": round(passed_count / total, 4) if total else 0.0,
                "total_latency_ms": round((time.perf_counter() - stage_start) * 1000.0, 1),
                "scenarios": scenario_results,
            }
        )

    return {
        "runtime": runtime,
        "scenario_count": len(scenarios),
        "stages": stage_summaries,
    }
