"""Run one SQL migration file against the database in one transaction.

Usage:
    uv run python scripts/run_migration.py app/db/migrations/001_init.sql

Needs DATABASE_URL in .env. Never print the URL.
"""

import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()
sql = Path(sys.argv[1]).read_text()

with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
    conn.execute(sql)  # whole file in one transaction; rolls back on error
print("migration ok")
