# sql_agent/models.py
from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class SqlQueryResult(BaseModel):
    """Result of SQL query execution."""
    executed_sql: str
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    error: Optional[str] = None


class PlanStep(BaseModel):
    """
    One step in the plan.
    kind:
      - "sql"        — execute SQL query
      - "vacations"  — query vacations JSON tool
      - "final"      — final answer generation
    """
    id: int
    description: str
    kind: Literal["sql", "vacations", "final"]
    # Arbitrary payload that LLM can set for itself (e.g., SQL template)
    meta: dict[str, Any] = Field(default_factory=dict)


class ExecutionContext(BaseModel):
    """
    Common execution context:
     - original question
     - all plan steps
     - step results
    """
    question: str
    plan: list[PlanStep] = Field(default_factory=list)
    step_results: dict[int, Any] = Field(default_factory=dict)

    def add_result(self, step_id: int, result: Any) -> None:
        self.step_results[step_id] = result

    def get_result(self, step_id: int) -> Any:
        return self.step_results.get(step_id)
