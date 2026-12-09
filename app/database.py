from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import DATABASE_URL, validate_database_config


@contextmanager
def connection():
    validate_database_config()
    with psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=10) as conn:
        yield conn


def initialize_database() -> None:
    with connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS research_sessions (
                id UUID PRIMARY KEY,
                title TEXT NOT NULL,
                research_question TEXT NOT NULL,
                objective TEXT NOT NULL DEFAULT '',
                scope TEXT NOT NULL DEFAULT '',
                researcher_name TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL CHECK (status IN ('draft', 'plan_review', 'approved')),
                original_plan JSONB,
                approved_plan JSONB,
                workflow_data JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_events (
                id BIGSERIAL PRIMARY KEY,
                research_id UUID NOT NULL REFERENCES research_sessions(id) ON DELETE CASCADE,
                event_type TEXT NOT NULL,
                details JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        conn.execute("ALTER TABLE research_sessions DROP CONSTRAINT IF EXISTS research_sessions_status_check")
        conn.execute("""
            ALTER TABLE research_sessions ADD CONSTRAINT research_sessions_status_check
            CHECK (status IN ('draft', 'plan_review', 'approved', 'source_review', 'ready_for_evidence', 'waiting_for_evidence_review', 'ready_for_report_instructions', 'waiting_for_draft_review', 'report_approved'))
        """)


def audit(conn, research_id, event_type: str, details: dict) -> None:
    conn.execute(
        "INSERT INTO audit_events (research_id, event_type, details) VALUES (%s, %s, %s)",
        (research_id, event_type, Jsonb(details)),
    )
