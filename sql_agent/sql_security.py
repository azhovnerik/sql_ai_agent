# sql_agent/sql_security.py
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class SqlSecurityConfig:
    default_limit: int = 200
    enable_select_star_blocking: bool = True


SELECT_STAR_PATTERN = re.compile(
    r"^\s*select\s+\*\s+from\s+",
    flags=re.IGNORECASE | re.DOTALL,
)


def rewrite_sql(query: str, config: SqlSecurityConfig | None = None) -> str:
    """
    Very simple and intentionally conservative rewriter:
    - if it sees `SELECT * FROM ...` without LIMIT — adds LIMIT default_limit.
    - can be extended further (whitelist tables, ban DDL/DML, etc.).
    """
    if config is None:
        config = SqlSecurityConfig()

    normalized = query.strip()
    # Already has LIMIT?
    has_limit = re.search(r"\blimit\b", normalized, flags=re.IGNORECASE) is not None

    if SELECT_STAR_PATTERN.match(normalized) and not has_limit:
        limit_clause = f" LIMIT {config.default_limit}"
        if normalized.endswith(";"):
            normalized = normalized[:-1] + limit_clause + ";"
        else:
            normalized = normalized + limit_clause

    return normalized
