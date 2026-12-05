"""Evaluation and Training Dataset Builder & Validator for PROJECT ECHO."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any
from uuid import UUID

from configuration.settings import BACKEND_DIR, Settings, get_settings
from database.postgres_connection import execute_statement
from utilities.file_hashing import compute_sha256_text

SAMPLE_DATA_DIR = BACKEND_DIR.parent / "sample_data"


class EvaluationDatasetService:
    """Builds leak-free training and evaluation datasets from PROJECT ECHO knowledge."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def build_project_echo_cases(self, *, split: str = "eval") -> list[dict[str, Any]]:
        """Generate grounded evaluation or training cases covering all core ECHO tasks."""
        if split == "train":
            return self._build_training_cases()
        return self._build_evaluation_cases()

    @staticmethod
    def _build_evaluation_cases() -> list[dict[str, Any]]:
        """Held-out evaluation cases grounded in PROJECT ECHO sample organizational records."""
        return [
            {
                "case_id": "eval-qa-001",
                "task_type": "organizational_qa",
                "instruction": "Answer using organizational evidence and cite the exact source document.",
                "input": "Why did Project Phoenix replace shared static API keys with RS256 JWTs?",
                "context": "Q3 Architecture & Platform Sync Meeting Notes (meeting_notes.txt)",
                "expected_output": (
                    "Project Phoenix migrated from shared static API keys to short-lived 15-minute RS256 JWTs "
                    "issued by Supabase Auth because static API keys lacked per-tenant auditability and caused SOC2 compliance warnings."
                ),
                "expected_source_document": "meeting_notes.txt",
                "project_id": "project-phoenix",
                "is_synthetic": False,
            },
            {
                "case_id": "eval-dec-002",
                "task_type": "decision_extraction",
                "instruction": "Identify the rejected authentication alternatives and the reasons they were rejected.",
                "input": "Which alternatives were considered and rejected during Project Phoenix's auth migration?",
                "context": "meeting_notes.txt",
                "expected_output": (
                    "mTLS certificates were rejected due to operational rotation overhead across 14 microservices, "
                    "and OAuth2 opaque introspection was rejected due to an extra 18ms latency per hop."
                ),
                "expected_source_document": "meeting_notes.txt",
                "project_id": "project-phoenix",
                "is_synthetic": False,
            },
            {
                "case_id": "eval-fkd-003",
                "task_type": "forgotten_knowledge_discovery",
                "instruction": "Identify historical problems and verified solutions from other projects relevant to the current issue.",
                "input": (
                    "Project Orion's FastAPI + psycopg3 telemetry service hits connection timeout expired and "
                    "DuplicatePreparedStatement: prepared statement already exists on Supabase pooler port 6543."
                ),
                "context": "current_database_issue.txt vs historical_database_issue.txt & historical_solution.txt",
                "expected_output": (
                    "Project Phoenix faced the identical INC-412 issue. Set prepare_threshold=None in psycopg3 "
                    "for PgBouncer port 6543, cap pool_size=5 and max_overflow=5, use port 5432 only for migrations, "
                    "and enforce statement_timeout=15000 and idle_in_transaction_session_timeout=30000."
                ),
                "expected_source_document": "historical_solution.txt",
                "project_id": "project-orion",
                "is_synthetic": False,
            },
            {
                "case_id": "eval-sol-004",
                "task_type": "historical_solution_identification",
                "instruction": "Retrieve the exact psycopg3 connection configuration recommended for Supabase transaction pooler.",
                "input": "How did Elena Rostova fix DuplicatePreparedStatement errors on port 6543?",
                "context": "historical_solution.txt",
                "expected_output": (
                    "Explicitly set prepare_threshold=None in psycopg3 connection kwargs when using Supabase PgBouncer port 6543."
                ),
                "expected_source_document": "historical_solution.txt",
                "project_id": "project-phoenix",
                "is_synthetic": False,
            },
            {
                "case_id": "eval-conf-005",
                "task_type": "conflict_identification",
                "instruction": "Detect policy contradictions across organizational documents without guessing which is correct.",
                "input": "Compare Project Phoenix's API gateway timeout and Redis caching rules between Q3 meeting notes and Q4 report.",
                "context": "meeting_notes.txt vs project_report.txt",
                "expected_output": (
                    "Conflict detected: meeting_notes.txt mandates disabling Redis caching on /billing/invoices and a 15-second gateway timeout, "
                    "whereas project_report.txt increases the /billing/invoices batch export timeout to 120 seconds and re-enables Redis caching with a 300s TTL."
                ),
                "expected_source_document": "project_report.txt",
                "project_id": "project-phoenix",
                "is_synthetic": False,
            },
            {
                "case_id": "eval-ret-006",
                "task_type": "document_retrieval",
                "instruction": "Retrieve the verified p99 database acquisition latency after applying SOL-412.",
                "input": "What was the p99 database acquisition latency improvement after implementing SOL-412?",
                "context": "historical_solution.txt",
                "expected_output": "p99 database acquisition latency dropped from 4,200ms to 11ms at 2,400 req/s.",
                "expected_source_document": "historical_solution.txt",
                "project_id": "project-phoenix",
                "is_synthetic": False,
            },
            {
                "case_id": "eval-neg-007",
                "task_type": "source_grounded_answering",
                "instruction": "Abstain when organizational records contain no supporting evidence.",
                "input": "What Kubernetes Helm chart version did Project Vega use for GraphQL federation in 2024?",
                "context": "No matching organizational record exists.",
                "expected_output": "I could not find sufficient supporting information in the organization's stored knowledge.",
                "expected_source_document": None,
                "project_id": "none",
                "is_synthetic": True,
            },
        ]

    @staticmethod
    def _build_training_cases() -> list[dict[str, Any]]:
        """Separate training split for Adaptive Data / AutoScientist (never mixed with eval cases)."""
        return [
            {
                "case_id": "train-001",
                "task_type": "decision_extraction",
                "instruction": "Extract the decision, reasoning, and owner from the organizational meeting note.",
                "input": "Meeting Note: Billing team decided to keep 15s upstream timeout to prevent cascading worker starvation.",
                "context": "Synthetic training example modeled on PROJECT ECHO structure.",
                "expected_output": "Decision: Enforce 15s upstream timeout. Reasoning: Prevent cascading worker thread starvation.",
                "source_reference": "synthetic:train-001",
                "project_id": "synthetic-training",
                "is_synthetic": True,
            },
            {
                "case_id": "train-002",
                "task_type": "forgotten_knowledge_discovery",
                "instruction": "Explain why a historical database pooler fix helps a new service experiencing prepared statement collisions.",
                "input": "Current issue: async API workers hit DuplicatePreparedStatement on PgBouncer transaction mode.",
                "context": "Historical fix: disable prepared statement caching via prepare_threshold=None.",
                "expected_output": "PgBouncer transaction pooling multiplexes backend connections across clients, so disabling automatic prepared statements resolves statement collisions.",
                "source_reference": "synthetic:train-002",
                "project_id": "synthetic-training",
                "is_synthetic": True,
            },
            {
                "case_id": "train-003",
                "task_type": "conflict_identification",
                "instruction": "Identify contradictions between two policy statements without inventing a resolution.",
                "input": "Doc A: Caching TTL must be 0s (disabled). Doc B: Caching TTL set to 600s for read endpoints.",
                "context": "Synthetic conflict training sample.",
                "expected_output": "Contradictory caching policy: Doc A prohibits caching while Doc B configures a 600s TTL. Human review required.",
                "source_reference": "synthetic:train-003",
                "project_id": "synthetic-training",
                "is_synthetic": True,
            },
            {
                "case_id": "train-004",
                "task_type": "source_grounded_answering",
                "instruction": "Refuse to speculate when organizational evidence is absent.",
                "input": "Question: What was the Q1 cloud budget approval signature date? Evidence: None found.",
                "context": "No retrieved chunks.",
                "expected_output": "I could not find sufficient supporting information in the organization's stored knowledge.",
                "source_reference": "synthetic:train-004",
                "project_id": "synthetic-training",
                "is_synthetic": True,
            },
        ]

    def export_jsonl(self, cases: list[dict[str, Any]], output_path: Path) -> dict[str, Any]:
        """Validate and write dataset cases to JSONL."""
        validation = self.validate_cases(cases)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as f:
            for item in cases:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
        return {"file_path": str(output_path), "row_count": len(cases), "validation": validation}

    @staticmethod
    def validate_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
        """Verify schema completeness, duplicate-free inputs, and source reference preservation."""
        seen_hashes: set[str] = set()
        duplicates = 0
        invalid = 0
        missing_sources = 0

        for item in cases:
            if not item.get("instruction") or not item.get("input") or not item.get("expected_output"):
                invalid += 1
            if not item.get("expected_source_document") and not item.get("source_reference") and item.get("task_type") != "source_grounded_answering":
                missing_sources += 1
            key = compute_sha256_text(f"{item.get('instruction', '')}::{item.get('input', '')}")
            if key in seen_hashes:
                duplicates += 1
            seen_hashes.add(key)

        return {
            "total_rows": len(cases),
            "invalid_rows": invalid,
            "duplicate_rows": duplicates,
            "missing_source_rows": missing_sources,
            "is_valid": invalid == 0 and duplicates == 0,
        }

    async def save_dataset_metadata(
        self,
        *,
        organization_id: UUID | str,
        name: str,
        version: str,
        split: str,
        file_path: str,
        cases: list[dict[str, Any]],
        source_type: str = "project_echo",
        adaption_dataset_id: str | None = None,
    ) -> UUID:
        dataset_id = uuid.uuid4()
        if not self.settings.supabase_db_url:
            return dataset_id

        await execute_statement(
            """
            INSERT INTO evaluation_datasets (
                id, organization_id, name, version, split, source_type,
                adaption_dataset_id, file_path, row_count
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(dataset_id),
                str(organization_id),
                name,
                version,
                split,
                source_type,
                adaption_dataset_id,
                file_path,
                len(cases),
            ),
            organization_id=str(organization_id),
        )
        for c in cases:
            await execute_statement(
                """
                INSERT INTO evaluation_cases (
                    id, organization_id, dataset_id, task_type, instruction,
                    input_text, context, expected_output, expected_source_document, is_synthetic
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    str(uuid.uuid4()),
                    str(organization_id),
                    str(dataset_id),
                    c["task_type"],
                    c["instruction"],
                    c["input"],
                    c.get("context"),
                    c["expected_output"],
                    c.get("expected_source_document") or c.get("source_reference"),
                    bool(c.get("is_synthetic", False)),
                ),
                organization_id=str(organization_id),
            )
        return dataset_id
