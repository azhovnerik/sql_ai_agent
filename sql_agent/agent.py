# sql_agent/agent.py
from __future__ import annotations

from datetime import date
from textwrap import dedent
from typing import Any

from .db import execute_sql_safe
from .llm_client import LLMClient
from .models import ExecutionContext, PlanStep, SqlQueryResult
from .vacation_tool import get_vacations_summary_for_clickup_users


class SqlAgent:
    """
    Agent with explicit planning:
      1. LLM builds a plan (list of PlanStep).
      2. For each step:
         - if kind == "sql"      → LLM generates SQL, we execute it, on error we ask LLM to fix it.
         - if kind == "vacations"→ call vacations_tool.
         - if kind == "final"    → LLM receives all results and writes final answer.
    """

    def __init__(self, llm: LLMClient, schema_hint: str | None = None) -> None:
        self.llm = llm
        self.schema_hint = schema_hint or "No schema information available."
        self.total_prompt_tokens = 0
        self.total_completion_tokens = 0
        self.total_tokens = 0

    async def answer(self, question: str) -> str:
        # Reset token counters
        self.total_prompt_tokens = 0
        self.total_completion_tokens = 0
        self.total_tokens = 0

        print("\n" + "="*80)
        print("🤖 SQL AGENT START")
        print("="*80)

        # Show LLM model info
        llm_name = getattr(self.llm, 'model', 'Unknown')
        if hasattr(self.llm, '__class__'):
            llm_class = self.llm.__class__.__name__
            print(f"🔧 LLM: {llm_class} (model: {llm_name})")

        print(f"📝 Question: {question}")
        print()

        ctx = ExecutionContext(question=question)
        ctx.plan = await self._make_plan(ctx)
        await self._execute_plan(ctx)

        # final answer should be in the last step with kind == "final"
        final_step = next(
            (s for s in ctx.plan if s.kind == "final"),
            None,
        )
        if final_step is None:
            return "Agent could not create a final answer step."

        final_result = ctx.get_result(final_step.id)

        print("\n" + "="*80)
        print("✅ SQL AGENT COMPLETE")
        print("="*80)
        print(f"💰 TOTAL TOKEN USAGE:")
        print(f"   Prompt tokens: {self.total_prompt_tokens:,}")
        print(f"   Completion tokens: {self.total_completion_tokens:,}")
        print(f"   Total tokens: {self.total_tokens:,}")
        print("="*80 + "\n")

        if isinstance(final_result, str):
            return final_result
        return str(final_result)

    def _log_tokens(self, step_name: str, prompt_tokens: int, completion_tokens: int, total_tokens: int) -> None:
        """Log token usage for a step and update totals."""
        self.total_prompt_tokens += prompt_tokens
        self.total_completion_tokens += completion_tokens
        self.total_tokens += total_tokens
        print(f"💰 Tokens used: {total_tokens:,} (prompt: {prompt_tokens:,}, completion: {completion_tokens:,})")

    # ---------- 1. Planning ----------

    async def _make_plan(self, ctx: ExecutionContext) -> list[PlanStep]:
        print("📋 STEP 1: Planning")
        print("-" * 80)
        print("🤔 Asking LLM to create execution plan...")

        system = "You are a senior data analyst who plans how to answer questions using SQL and a vacations tool."
        user = (
            f"""
            User question:
            {ctx.question}

            AVAILABLE TOOLS:
            1. SQL: Query database tables (employee, team, project, task, etc.)
               - employee.vacation_left: remaining vacation days (current balance only)
               - employee.clickup_id: REQUIRED to link with vacations tool
            2. Vacations tool: ONLY source for detailed vacation history - returns:
               - total_days: total vacation days taken (from history)
               - intervals: list of ALL vacation periods with dates (start, end, days)
               - Can count frequency: len(intervals) = number of times employee took vacation
               - REQUIRES: clickup_id from SQL step to match employees

            IMPORTANT DATA SOURCES:
            - SQL employee.vacation_left: current vacation balance (remaining days)
            - Vacations tool: detailed history (when, how long, how many times)
            - For "who took vacation most often" → use vacations tool len(intervals)
            - For "remaining vacation days" → use SQL employee.vacation_left
            - For "vacation periods/dates/history" → use vacations tool

            CRITICAL: When planning to use vacations tool:
            - SQL step MUST select employee.clickup_id (not just employee_id and name)
            - Vacations tool needs clickup_id to match employees with JSON vacation data
            - Format: SELECT employee_id, name, clickup_id FROM employee WHERE ...

            Your task:
            1. Decompose the question into 2-5 ordered steps.
            2. Each step must have:
               - an id (integer starting from 1),
               - a description,
               - a kind: "sql", "vacations", or "final".
               - meta: metadata object (see below)
            3. "final" step should be last and must produce a natural language answer.

            IMPORTANT - vacations step meta:
            If you create a "vacations" step that needs employee data from a previous SQL step:
            - Set meta.employee_clickup_ids_sql_step_id to the ID of that SQL step
            - Example: {{"id": 2, "kind": "vacations", "meta": {{"employee_clickup_ids_sql_step_id": 1}}}}

            Output ONLY valid JSON list of steps, like:
            [
              {{"id": 1, "description": "Get employees with clickup_id", "kind": "sql", "meta": {{}}}},
              {{"id": 2, "description": "Get vacations", "kind": "vacations", "meta": {{"employee_clickup_ids_sql_step_id": 1}}}},
              {{"id": 3, "description": "Answer", "kind": "final", "meta": {{}}}}
            ]
            """
        )

        response = await self.llm.chat(system=system, user=user)
        self._log_tokens("Planning", response.prompt_tokens, response.completion_tokens, response.total_tokens)

        import json

        try:
            # Strip markdown code blocks if present (Claude Sonnet 4.5 wraps JSON in ```json ... ```)
            content = response.content.strip()
            if content.startswith("```"):
                lines = content.split("\n")
                # Remove first line (```json or ```) and last line (```)
                if len(lines) >= 3 and lines[-1].strip() == "```":
                    content = "\n".join(lines[1:-1])

            data = json.loads(content)
            plan = [PlanStep.model_validate(item) for item in data]
        except Exception as e:
            print(f"⚠️  Failed to parse plan JSON: {e}")
            print(f"   Raw LLM response (first 500 chars):\n{response.content[:500]}")
            print("   Using fallback plan...")
            # fallback: simple plan with one step + final
            plan = [
                PlanStep(id=1, description="Gather data using SQL.", kind="sql"),
                PlanStep(id=2, description="Explain the result.", kind="final"),
            ]

        print(f"\n✓ Plan created with {len(plan)} steps:")
        for step in plan:
            emoji = "🗄️ " if step.kind == "sql" else "🏖️ " if step.kind == "vacations" else "📝"
            print(f"   {emoji} Step {step.id} [{step.kind}]: {step.description}")
        print()

        return plan


    # ---------- 2. Plan Execution ----------

    async def _execute_plan(self, ctx: ExecutionContext) -> None:
        for step in ctx.plan:
            if step.kind == "sql":
                result = await self._execute_sql_step(ctx, step)
            elif step.kind == "vacations":
                result = await self._execute_vacations_step(ctx, step)
            else:
                result = await self._execute_final_step(ctx, step)
            ctx.add_result(step.id, result)

    # ---------- 2.1. SQL Step ----------

    async def _execute_sql_step(self, ctx: ExecutionContext, step: PlanStep) -> SqlQueryResult:
        """
        1. Ask LLM to generate SQL for this step.
        2. Execute it.
        3. If error - ask LLM to fix the query (up to N attempts).
        """
        print(f"🗄️  STEP {step.id}: SQL Query - {step.description}")
        print("-" * 80)
        print("🤔 Asking LLM to generate SQL query...")

        sql = await self._generate_sql_for_step(ctx, step)

        print(f"\n📄 Generated SQL:\n{sql}\n")

        max_attempts = 7
        attempt = 0
        last_result: SqlQueryResult | None = None

        while attempt < max_attempts:
            attempt += 1
            print(f"⚙️  Executing SQL (attempt {attempt}/{max_attempts})...")
            result = execute_sql_safe(sql)
            last_result = result

            if not result.error:
                print(f"✓ Query executed successfully!")
                print(f"   Rows returned: {result.row_count}")
                if result.row_count > 0:
                    print(f"   Sample (first 3 rows): {result.rows[:3]}")
                print()
                return result

            # Error - ask LLM to fix SQL
            print(f"❌ SQL Error: {result.error}")
            print(f"🔧 Asking LLM to fix the query...")

            sql = await self._fix_sql(
                broken_sql=sql,
                error_message=result.error,
                ctx=ctx,
                step=step,
            )
            print(f"\n📄 Fixed SQL:\n{sql}\n")

        print(f"⚠️  Failed to execute SQL after {max_attempts} attempts\n")
        return last_result or SqlQueryResult(
            executed_sql=sql,
            rows=[],
            row_count=0,
            error="Failed to execute SQL after multiple attempts.",
        )

    async def _generate_sql_for_step(self, ctx: ExecutionContext, step: PlanStep) -> str:
        prev_results_text = self._format_previous_results(ctx, upto_step_id=step.id)

        system = "You are an expert PostgreSQL query writer."
        user = dedent(
            f"""
            Task description for this step:
            {step.description}

            Original user question:
            {ctx.question}

            Database schema:
            {self.schema_hint}

            Previous steps results (if any):
            {prev_results_text}

            IMPORTANT INSTRUCTIONS:
            1. Carefully analyze the [examples: ...] in the schema - they show actual data in each field
            2. Use example values to understand what data each field contains
            3. Do NOT assume field meanings from field names alone - check the examples first
            4. If no status/active field exists in schema, do NOT try to filter by status
            5. If this query is for employees who will be used with vacations tool later:
               MUST include clickup_id in SELECT (e.g., SELECT employee_id, name, clickup_id ...)

            Please write a single PostgreSQL SELECT query (no INSERT/UPDATE/DELETE, no DDL).
            Return ONLY the SQL, no explanations, no markdown.
            """,
        )
        response = await self.llm.chat(system=system, user=user)
        self._log_tokens(f"SQL generation (step {step.id})", response.prompt_tokens, response.completion_tokens, response.total_tokens)
        return response.content.strip()

    async def _fix_sql(
            self,
            broken_sql: str,
            error_message: str,
            ctx: ExecutionContext,
            step: PlanStep,
    ) -> str:
        system = "You are an expert in debugging PostgreSQL queries."
        user = dedent(
            f"""
            The following SQL query failed:

            {broken_sql}

            Error from PostgreSQL:
            {error_message}

            Database schema:
            {self.schema_hint}

            IMPORTANT INSTRUCTIONS:
            1. Carefully analyze the [examples: ...] in the schema - they show actual data in each field
            2. Use example values to understand what data each field contains
            3. Do NOT assume field meanings from field names alone - check the examples first
            4. If no status/active field exists in schema, do NOT try to filter by status

            Please provide a corrected SQL query that keeps the original intent.
            Return ONLY the SQL, no explanations, no markdown.
            """,
        )
        response = await self.llm.chat(system=system, user=user)
        self._log_tokens(f"SQL fix (step {step.id})", response.prompt_tokens, response.completion_tokens, response.total_tokens)
        return response.content.strip()

    # ---------- 2.2. Vacations Step ----------

    async def _execute_vacations_step(self, ctx: ExecutionContext, step: PlanStep) -> Any:
        """
        Expect LLM to provide in step meta:
          - from_date (string 'YYYY-MM-DD'),
          - employee_clickup_ids_sql_step_id (id of SQL step where employees/their clickup_ids were fetched),
            or just a list of ids.
        """
        print(f"🏖️  STEP {step.id}: Vacations - {step.description}")
        print("-" * 80)

        meta = step.meta or {}
        from_date_str: str = meta.get("from_date", "2025-01-01")
        from_date = date.fromisoformat(from_date_str)

        print(f"📅 Vacation period from: {from_date}")

        employee_step_id = meta.get("employee_clickup_ids_sql_step_id")
        clickup_ids: list[int] = []

        if employee_step_id is not None:
            print(f"📊 Extracting ClickUp IDs from step {employee_step_id}...")
            sql_result = ctx.get_result(employee_step_id)
            if isinstance(sql_result, SqlQueryResult):
                for row in sql_result.rows:
                    raw_id = row.get("clickup_id") or row.get("clickup_user_id")
                    if raw_id is None:
                        continue
                    try:
                        clickup_ids.append(int(raw_id))
                    except ValueError:
                        # if clickup_id is stored in DB as string like '48465591'
                        try:
                            clickup_ids.append(int(str(raw_id)))
                        except Exception:  # noqa: BLE001
                            continue
        else:
            clickup_ids = [int(x) for x in meta.get("clickup_user_ids", [])]

        print(f"👥 Found {len(clickup_ids)} ClickUp user IDs")
        print(f"🔍 Fetching vacation data from JSON...")

        summaries = get_vacations_summary_for_clickup_users(clickup_ids, from_date)

        print(f"✓ Vacation summaries retrieved: {len(summaries)} employees")
        print()

        return [s.model_dump() for s in summaries]

    # ---------- 2.3. Final Step ----------

    async def _execute_final_step(self, ctx: ExecutionContext, step: PlanStep) -> str:
        print(f"📝 STEP {step.id}: Final Answer - {step.description}")
        print("-" * 80)
        print("📊 Aggregating results from all previous steps...")

        formatted_results = self._format_all_results(ctx)

        print("🤔 Asking LLM to generate final answer in Ukrainian...")

        system = "You are a helpful assistant who explains data analysis results in Ukrainian."
        user = dedent(
            f"""
            User question:
            {ctx.question}

            Below are the results of previous steps (SQL queries and vacation summaries):

            {formatted_results}

            Please provide a concise, well-structured answer in Ukrainian,
            based strictly on the provided data. If something is ambiguous,
            explicitly say so.
            """,
        )
        response = await self.llm.chat(system=system, user=user)
        self._log_tokens(f"Final answer (step {step.id})", response.prompt_tokens, response.completion_tokens, response.total_tokens)

        print("✓ Final answer generated")
        print()

        return response.content

    # ---------- helpers ----------

    def _format_previous_results(self, ctx: ExecutionContext, upto_step_id: int) -> str:
        parts: list[str] = []
        for step in ctx.plan:
            if step.id >= upto_step_id:
                break
            res = ctx.get_result(step.id)
            if isinstance(res, SqlQueryResult):
                parts.append(
                    f"Step {step.id} ({step.description}):\n"
                    f"SQL: {res.executed_sql}\n"
                    f"Rows sample (up to 5): {res.rows[:5]}\n",
                )
            else:
                parts.append(f"Step {step.id} ({step.description}): {res}\n")
        return "\n".join(parts) if parts else "No previous results."

    def _format_all_results(self, ctx: ExecutionContext) -> str:
        parts: list[str] = []
        for step in ctx.plan:
            res = ctx.get_result(step.id)
            if isinstance(res, SqlQueryResult):
                parts.append(
                    f"[SQL step {step.id}] {step.description}\n"
                    f"SQL: {res.executed_sql}\n"
                    f"Row count: {res.row_count}\n"
                    f"All rows: {res.rows}\n",
                )
            else:
                parts.append(
                    f"[Step {step.id}] {step.description}\n"
                    f"Result: {res}\n",
                )
        return "\n".join(parts)
