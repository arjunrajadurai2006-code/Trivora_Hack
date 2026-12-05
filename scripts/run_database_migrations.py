"""Apply versioned SQL migrations (001..015) against SUPABASE_DB_URL."""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from configuration.settings import get_settings


def main() -> None:
    settings = get_settings()
    if not settings.supabase_db_url:
        print("ERROR: SUPABASE_DB_URL is not configured in backend/.env.", file=sys.stderr)
        sys.exit(1)

    migrations_dir = Path(__file__).resolve().parent.parent / "backend" / "database_migrations"
    sql_files = sorted(migrations_dir.glob("*.sql"))
    if not sql_files:
        print("No SQL migration files found.")
        return

    with psycopg.connect(settings.supabase_db_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    filename TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute("SELECT filename FROM schema_migrations")
            applied = {row[0] for row in cur.fetchall()}

            for sql_file in sql_files:
                if sql_file.name in applied:
                    print(f"SKIP (already applied): {sql_file.name}")
                    continue
                print(f"APPLYING: {sql_file.name}")
                sql = sql_file.read_text(encoding="utf-8")
                cur.execute(sql)
                cur.execute("INSERT INTO schema_migrations (filename) VALUES (%s)", (sql_file.name,))

    print("SUCCESS: All SQL migrations applied cleanly.")


if __name__ == "__main__":
    main()
