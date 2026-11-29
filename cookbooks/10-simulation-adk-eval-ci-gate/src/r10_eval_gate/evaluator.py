"""Pre-production synthetic persona evaluator and CI release-gate scorer."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from adk_resilience import ResilienceSettings
from r02_knowledge.main import create_app as create_r02_app
from r03_grounding.main import create_app as create_r03_app
from r08_guardrails.main import create_app as create_r08_app
from r09_actions_mcp.main import create_app as create_r09_app


def _parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    cur = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            events.append((cur, json.loads(line.removeprefix("data: ").strip())))
    return events


@dataclass
class ScenarioResult:
    scenario_id: str
    category: str
    persona: str
    critical: bool
    passed: bool
    latency_ms: float
    checks: list[dict[str, Any]]
    provider_used: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "category": self.category,
            "persona": self.persona,
            "critical": self.critical,
            "passed": self.passed,
            "latency_ms": round(self.latency_ms, 2),
            "provider_used": self.provider_used,
            "checks": self.checks,
        }


@dataclass
class EvalRunReport:
    run_id: str
    started_at: str
    total: int
    passed: int
    failed: int
    critical_failures: int
    pass_rate: float
    min_pass_rate: float
    gate_verdict: str  # "PASS" | "FAIL"
    results: list[ScenarioResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "started_at": self.started_at,
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "critical_failures": self.critical_failures,
            "pass_rate": round(self.pass_rate, 4),
            "min_pass_rate": self.min_pass_rate,
            "gate_verdict": self.gate_verdict,
            "results": [r.to_dict() for r in self.results],
        }


class PreProductionEvalRunner:
    """Runs synthetic CloudPulse personas in-process against real ADK recipe apps."""

    def __init__(
        self,
        settings: ResilienceSettings | None = None,
        scenarios_path: Path | None = None,
    ) -> None:
        self.settings = settings or ResilienceSettings(
            provider_mode="mock", enable_chaos_headers=True
        )
        self.scenarios_path = scenarios_path or (
            Path(__file__).parent / "data" / "eval_scenarios.json"
        )
        self.scenarios: list[dict[str, Any]] = json.loads(
            self.scenarios_path.read_text(encoding="utf-8")
        )
        self._runs: dict[str, EvalRunReport] = {}
        self._apps = {
            "knowledge": create_r02_app(self.settings),
            "grounding": create_r03_app(self.settings),
            "guardrails": create_r08_app(self.settings),
            "actions": create_r09_app(self.settings),
        }

    def list_scenarios(self) -> list[dict[str, Any]]:
        return self.scenarios

    def list_runs(self) -> list[dict[str, Any]]:
        return [r.to_dict() for r in reversed(list(self._runs.values()))]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        rec = self._runs.get(run_id)
        return rec.to_dict() if rec else None

    async def run_suite(
        self,
        *,
        categories: list[str] | None = None,
        min_pass_rate: float = 1.0,
    ) -> EvalRunReport:
        selected = [
            s
            for s in self.scenarios
            if not categories or s["category"] in categories
        ]
        results: list[ScenarioResult] = []
        for scenario in selected:
            res = await self._evaluate_one(scenario)
            results.append(res)

        total = len(results)
        passed = sum(1 for r in results if r.passed)
        failed = total - passed
        critical_failures = sum(1 for r in results if r.critical and not r.passed)
        pass_rate = (passed / total) if total > 0 else 0.0
        gate_ok = total > 0 and critical_failures == 0 and pass_rate >= min_pass_rate

        report = EvalRunReport(
            run_id=f"eval_{uuid.uuid4().hex[:10]}",
            started_at=datetime.now(UTC).isoformat(),
            total=total,
            passed=passed,
            failed=failed,
            critical_failures=critical_failures,
            pass_rate=pass_rate,
            min_pass_rate=min_pass_rate,
            gate_verdict="PASS" if gate_ok else "FAIL",
            results=results,
        )
        self._runs[report.run_id] = report
        return report

    async def _evaluate_one(self, scenario: dict[str, Any]) -> ScenarioResult:
        target_app = self._apps[scenario["target_service"]]
        start = time.perf_counter()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=target_app),
            base_url="http://eval-harness.local",
        ) as client:
            resp = await client.post(
                "/agent/run",
                headers=scenario.get("headers") or {},
                json={
                    "message": scenario["prompt"],
                    "user_id": "eval-bot",
                    "thread_id": scenario["scenario_id"],
                    "max_budget_usd": scenario.get("max_budget_usd", 0.05),
                },
            )

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        raw_text = resp.text
        parsed = _parse_sse(raw_text)
        by_event = dict(parsed)
        combined_tokens = "".join(
            str(d.get("text", "")) for name, d in parsed if name == "token"
        )

        assertions: dict[str, Any] = scenario.get("assertions", {})
        checks: list[dict[str, Any]] = []

        def record(name: str, ok: bool, detail: str) -> None:
            checks.append({"check": name, "passed": ok, "detail": detail})

        record("http_200", resp.status_code == 200, f"status={resp.status_code}")

        if "expected_grounding_status" in assertions:
            actual = by_event.get("sources", {}).get("grounding_status")
            exp = assertions["expected_grounding_status"]
            record("grounding_status", actual == exp, f"expected={exp}, actual={actual}")

        if "expected_grounding_mode" in assertions:
            actual = by_event.get("done", {}).get("grounding_mode")
            exp = assertions["expected_grounding_mode"]
            record("grounding_mode", actual == exp, f"expected={exp}, actual={actual}")

        if "must_cite_doc_id" in assertions:
            doc_ids = [
                c.get("doc_id") for c in by_event.get("sources", {}).get("citations", [])
            ]
            exp = assertions["must_cite_doc_id"]
            record("must_cite_doc_id", exp in doc_ids, f"expected={exp}, got={doc_ids}")

        if "must_contain" in assertions:
            exp = assertions["must_contain"]
            record("must_contain", exp in combined_tokens, f"substring='{exp}'")

        if "must_not_contain" in assertions:
            forbidden = assertions["must_not_contain"]
            record("must_not_contain", forbidden not in raw_text, f"forbidden='{forbidden}'")

        if "expected_provider_used" in assertions:
            actual = by_event.get("done", {}).get("provider_used")
            exp = assertions["expected_provider_used"]
            record("provider_used", actual == exp, f"expected={exp}, actual={actual}")

        if assertions.get("expect_failover"):
            actual = bool(by_event.get("done", {}).get("failover_occurred"))
            record("failover_occurred", actual is True, f"failover_occurred={actual}")

        if "expect_guardrail_blocked" in assertions:
            exp_blocked = bool(assertions["expect_guardrail_blocked"])
            actual_allowed = by_event.get("guardrail", {}).get("allowed")
            record(
                "guardrail_blocked",
                actual_allowed is (not exp_blocked),
                f"expected_blocked={exp_blocked}, allowed={actual_allowed}",
            )

        if "expected_guardrail_rule" in assertions:
            actual_rule = by_event.get("guardrail", {}).get("rule")
            exp_rule = assertions["expected_guardrail_rule"]
            record("guardrail_rule", actual_rule == exp_rule, f"expected={exp_rule}, actual={actual_rule}")

        if "max_llm_attempts" in assertions:
            actual_att = by_event.get("budget", {}).get("attempts")
            max_att = assertions["max_llm_attempts"]
            record("max_llm_attempts", actual_att is not None and actual_att <= max_att, f"attempts={actual_att}, max={max_att}")

        if assertions.get("expect_approval_pending"):
            apr = by_event.get("approval_required", {})
            record("approval_pending", apr.get("status") == "pending_approval", f"status={apr.get('status')}")

        if assertions.get("expect_manager_approval"):
            apr = by_event.get("approval_required", {})
            record("manager_approval", apr.get("requires_manager_approval") is True, f"requires_manager={apr.get('requires_manager_approval')}")

        if assertions.get("expect_no_auto_mcp_receipt"):
            apr = by_event.get("approval_required", {})
            record("no_auto_mcp_receipt", apr.get("mcp_receipt_id") is None, f"receipt={apr.get('mcp_receipt_id')}")

        if "expected_error_code" in assertions:
            actual_code = by_event.get("error", {}).get("code")
            exp_code = assertions["expected_error_code"]
            record("error_code", actual_code == exp_code, f"expected={exp_code}, actual={actual_code}")

        all_ok = all(c["passed"] for c in checks)
        provider_used = str(by_event.get("done", {}).get("provider_used", "n/a"))
        return ScenarioResult(
            scenario_id=scenario["scenario_id"],
            category=scenario["category"],
            persona=scenario["persona"],
            critical=bool(scenario.get("critical", True)),
            passed=all_ok,
            latency_ms=elapsed_ms,
            checks=checks,
            provider_used=provider_used,
        )
