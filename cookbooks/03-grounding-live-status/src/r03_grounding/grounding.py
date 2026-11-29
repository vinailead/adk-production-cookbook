"""Provider-agnostic live status and release-feed grounding service."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_TOKEN_RE = re.compile(r"[a-z0-9-]+")


class LiveGroundingStore:
    """Queries fresh CloudPulse incident status and product updates (zero-spend local feed)."""

    def __init__(self, feed_path: Path | None = None) -> None:
        self.feed_path = feed_path or (Path(__file__).parent / "data" / "live_status_feed.json")
        self._payload: dict[str, Any] = json.loads(self.feed_path.read_text(encoding="utf-8"))

    @property
    def feed_version(self) -> str:
        return str(self._payload.get("feed_version", "unknown"))

    def snapshot(self) -> dict[str, Any]:
        return self._payload

    def query(self, query: str) -> dict[str, Any]:
        q = query.lower()
        tokens = set(_TOKEN_RE.findall(q))

        incidents: list[dict[str, Any]] = []
        for inc in self._payload.get("incidents", []):
            haystack = f"{inc['region']} {inc['component']} {inc['status']} {inc['summary']}".lower()
            region_short = inc["region"].split("-")[0] + "-" + inc["region"].split("-")[1]
            if (
                any(k in q for k in (inc["region"].lower(), region_short, inc["component"].lower()))
                or any(k in tokens for k in ("status", "outage", "degraded", "incident", "down", "webhook", "webhooks"))
                and any(w in haystack for w in tokens if len(w) >= 3)
            ):
                incidents.append(inc)

        # Fallback: if user asks generically about "status" or "outage" without specifying a region
        if not incidents and any(
            k in q for k in ("status", "outage", "degraded", "incident", "down")
        ):
            incidents = list(self._payload.get("incidents", []))

        updates: list[dict[str, Any]] = []
        for upd in self._payload.get("updates", []):
            haystack = f"{upd['title']} {upd['category']} {upd['summary']}".lower()
            if any(w in haystack for w in tokens if len(w) >= 4) or any(
                k in q for k in ("release", "update", "updates", "ship", "latest", "recent", "this month")
            ):
                updates.append(upd)

        sources: list[dict[str, Any]] = []
        for inc in incidents:
            sources.append(
                {
                    "doc_id": inc["incident_id"],
                    "title": f"Live Status: {inc['region']} — {inc['component']}",
                    "section": f"status={inc['status']}",
                    "effective_date": inc["updated_at"],
                    "quote": inc["summary"],
                    "score": 1.0,
                    "origin": "live_status",
                }
            )
        for upd in updates:
            sources.append(
                {
                    "doc_id": upd["update_id"],
                    "title": f"Release Note: {upd['title']}",
                    "section": upd["category"],
                    "effective_date": upd["published_at"],
                    "quote": upd["summary"],
                    "score": 0.95,
                    "origin": "live_updates",
                }
            )

        return {
            "status": "found" if (incidents or updates) else "not_determinable",
            "feed_version": self.feed_version,
            "incidents": incidents,
            "updates": updates,
            "sources": sources,
        }
