# sql_agent/schema_analyzer.py
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row


def analyze_database_schema(dsn: str) -> dict[str, Any]:
    """
    Analyze database schema and return comprehensive information about all tables.

    Returns:
        Dictionary with tables info including columns, types, constraints, and sample data
    """
    schema_info = {
        "generated_at": datetime.now().isoformat(),
        "tables": {},
    }

    with psycopg.connect(dsn) as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            # Get all tables
            cur.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_type = 'BASE TABLE'
                ORDER BY table_name
            """)
            tables = [row["table_name"] for row in cur.fetchall()]

            for table_name in tables:
                # Skip internal tables
                if table_name in ["alembic_version"]:
                    continue

                table_info = {
                    "columns": [],
                    "primary_key": [],
                    "foreign_keys": [],
                    "sample_values": {},
                }

                # Get columns info
                cur.execute("""
                    SELECT
                        column_name,
                        data_type,
                        character_maximum_length,
                        is_nullable,
                        column_default
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = %s
                    ORDER BY ordinal_position
                """, (table_name,))

                for col in cur.fetchall():
                    col_info = {
                        "name": col["column_name"],
                        "type": col["data_type"],
                        "nullable": col["is_nullable"] == "YES",
                    }
                    if col["character_maximum_length"]:
                        col_info["max_length"] = col["character_maximum_length"]
                    if col["column_default"]:
                        col_info["default"] = col["column_default"]

                    table_info["columns"].append(col_info)

                # Get primary key
                cur.execute("""
                    SELECT a.attname
                    FROM pg_index i
                    JOIN pg_attribute a ON a.attrelid = i.indrelid
                                       AND a.attnum = ANY(i.indkey)
                    WHERE i.indrelid = %s::regclass
                      AND i.indisprimary
                """, (f"public.{table_name}",))
                table_info["primary_key"] = [row["attname"] for row in cur.fetchall()]

                # Get foreign keys
                cur.execute("""
                    SELECT
                        kcu.column_name,
                        ccu.table_name AS foreign_table_name,
                        ccu.column_name AS foreign_column_name
                    FROM information_schema.table_constraints AS tc
                    JOIN information_schema.key_column_usage AS kcu
                        ON tc.constraint_name = kcu.constraint_name
                        AND tc.table_schema = kcu.table_schema
                    JOIN information_schema.constraint_column_usage AS ccu
                        ON ccu.constraint_name = tc.constraint_name
                        AND ccu.table_schema = tc.table_schema
                    WHERE tc.constraint_type = 'FOREIGN KEY'
                        AND tc.table_name = %s
                """, (table_name,))

                for fk in cur.fetchall():
                    table_info["foreign_keys"].append({
                        "column": fk["column_name"],
                        "references_table": fk["foreign_table_name"],
                        "references_column": fk["foreign_column_name"],
                    })

                # Get sample values for each column (first 3 distinct non-null values)
                for col_info in table_info["columns"]:
                    col_name = col_info["name"]
                    try:
                        # Use proper SQL identifier quoting
                        cur.execute(
                            f"""
                            SELECT DISTINCT "{col_name}"
                            FROM "{table_name}"
                            WHERE "{col_name}" IS NOT NULL
                            LIMIT 3
                            """
                        )
                        samples = [str(row[col_name]) for row in cur.fetchall()]
                        if samples:
                            table_info["sample_values"][col_name] = samples
                    except Exception:
                        # Skip if we can't get samples for this column
                        pass

                # Get row count
                cur.execute(f'SELECT COUNT(*) as count FROM "{table_name}"')
                table_info["row_count"] = cur.fetchone()["count"]

                schema_info["tables"][table_name] = table_info

    return schema_info


def save_schema_cache(schema_info: dict[str, Any], cache_path: Path) -> None:
    """Save schema info to JSON file."""
    cache_path.write_text(json.dumps(schema_info, indent=2, ensure_ascii=False))


def load_schema_cache(cache_path: Path) -> dict[str, Any] | None:
    """Load schema info from JSON file if it exists."""
    if not cache_path.exists():
        return None
    try:
        return json.loads(cache_path.read_text())
    except Exception:
        return None


def get_or_create_schema_cache(dsn: str, cache_path: Path, force_refresh: bool = False) -> dict[str, Any]:
    """
    Get schema cache from file or create it if doesn't exist.

    Args:
        dsn: Database connection string
        cache_path: Path to cache file
        force_refresh: If True, regenerate cache even if exists

    Returns:
        Schema information dictionary
    """
    if not force_refresh:
        cached = load_schema_cache(cache_path)
        if cached:
            print(f"✓ Using cached schema from {cache_path}")
            print(f"  Generated at: {cached.get('generated_at', 'unknown')}")
            return cached

    print(f"🔍 Analyzing database schema...")
    schema_info = analyze_database_schema(dsn)
    save_schema_cache(schema_info, cache_path)
    print(f"✓ Schema cache saved to {cache_path}")
    print(f"  Found {len(schema_info['tables'])} tables")

    return schema_info


def format_schema_for_llm(schema_info: dict[str, Any]) -> str:
    """
    Format schema information in a way that's easy for LLM to understand.

    Returns:
        Human-readable schema description
    """
    lines = ["DATABASE SCHEMA:\n"]

    for table_name, table_info in schema_info["tables"].items():
        lines.append(f"\nTable: {table_name}")
        lines.append(f"  Row count: {table_info['row_count']}")

        if table_info["primary_key"]:
            lines.append(f"  Primary key: {', '.join(table_info['primary_key'])}")

        lines.append("  Columns:")
        for col in table_info["columns"]:
            col_desc = f"    - {col['name']}: {col['type']}"
            if not col["nullable"]:
                col_desc += " NOT NULL"
            if "max_length" in col:
                col_desc += f" (max_length={col['max_length']})"

            # Add sample values if available
            if col["name"] in table_info["sample_values"]:
                samples = table_info["sample_values"][col["name"]]
                col_desc += f" [examples: {', '.join(samples[:3])}]"

            lines.append(col_desc)

        if table_info["foreign_keys"]:
            lines.append("  Foreign keys:")
            for fk in table_info["foreign_keys"]:
                lines.append(
                    f"    - {fk['column']} -> {fk['references_table']}.{fk['references_column']}"
                )

    lines.append("\n\nIMPORTANT NOTES:")
    lines.append("- Time fields (time_estimate, time_spent) are in milliseconds")
    lines.append("- To get hours: divide by 3,600,000")
    lines.append("- To get minutes: divide by 60,000")
    lines.append("- ALL employees in 'employee' table are active (no status field)")
    lines.append("- corporative_code is an employee identifier, NOT a status")

    return "\n".join(lines)
