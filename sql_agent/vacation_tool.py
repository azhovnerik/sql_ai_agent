# sql_agent/vacations_tool.py
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

# assume you have full schemas in vacation_requests.py
from vacation_requests import Snapshot  # type: ignore[import-not-found]


VACATIONS_JSON_PATH = Path(__file__).resolve().parent.parent / "vacation_requests.json"


@dataclass
class VacationInterval:
    start: date
    end: date
    days: int


class EmployeeVacationSummary(BaseModel):
    clickup_user_id: int
    total_days: int
    intervals: list[VacationInterval]


def _load_snapshot() -> Snapshot:
    raw = json.loads(VACATIONS_JSON_PATH.read_text())
    return Snapshot.model_validate(raw)


def _iter_vacation_requests_for_users(
        snapshot: Snapshot,
        user_ids: list[int],
        date_from: date,
) -> dict[int, list[VacationInterval]]:
    """
    Collect vacation intervals for each ClickUp user id
    (only type == 'Vacation', status == 'taken', starting from date_from).
    """
    result: dict[int, list[VacationInterval]] = {uid: [] for uid in user_ids}

    for req in snapshot.requests:
        if req.type != "Vacation":
            continue
        if req.status != "taken":
            continue

        # vacation belongs only to requester (who took the vacation)
        # assignees_ids are those who approve/process the request (managers/HR)
        if req.requester not in user_ids:
            continue

        start = req.start_date.date()
        end = req.due_date.date()

        if end < date_from:
            continue

        if start < date_from:
            start = date_from

        days = (end - start).days + 1
        interval = VacationInterval(start=start, end=end, days=days)

        result[req.requester].append(interval)

    return result


def get_vacations_summary_for_clickup_users(
        clickup_user_ids: list[int],
        date_from: date,
) -> list[EmployeeVacationSummary]:
    snapshot = _load_snapshot()
    raw = _iter_vacation_requests_for_users(snapshot, clickup_user_ids, date_from)

    summaries: list[EmployeeVacationSummary] = []
    for uid, intervals in raw.items():
        total_days = sum(i.days for i in intervals)
        summaries.append(
            EmployeeVacationSummary(
                clickup_user_id=uid,
                total_days=total_days,
                intervals=intervals,
            ),
        )
    return summaries
