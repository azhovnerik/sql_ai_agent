# main.py
import readline
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

from sql_agent.agent import SqlAgent
from sql_agent.db import get_connection_dsn
from sql_agent.llm_client import OpenRouterLLMClient
from sql_agent.schema_analyzer import format_schema_for_llm, get_or_create_schema_cache

# Load environment variables from .env file
load_dotenv()

# Ensure UTF-8 encoding for stdin/stdout
if sys.stdin.encoding != 'utf-8':
    sys.stdin.reconfigure(encoding='utf-8')
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')


async def main() -> None:
    # Load or create schema cache
    cache_path = Path(__file__).parent / "schema_cache.json"
    dsn = get_connection_dsn()

    print("🔄 Loading database schema...")
    schema_info = get_or_create_schema_cache(dsn, cache_path, force_refresh=False)
    schema_hint = format_schema_for_llm(schema_info)
    print()

    # Get question from user
    question = input("Enter your question: ").strip()

    # Create agent with schema
    agent = SqlAgent(llm=OpenRouterLLMClient(), schema_hint=schema_hint)
    answer = await agent.answer(question)
    print("\n=== Agent answer ===\n")
    print(answer)


if __name__ == "__main__":
    asyncio.run(main())
