"""Pydantic API boundary contracts for Recipe 01."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AgentRunRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    thread_id: str = Field(default="demo-thread", min_length=1, max_length=128)
    user_id: str = Field(default="demo-user", min_length=1, max_length=128)
    max_budget_usd: float | None = Field(default=None, gt=0.0, le=1.0)
