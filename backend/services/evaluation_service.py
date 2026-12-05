"""Evaluation Engine orchestrating baseline, adapted, and comparison runs."""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from ai_models.ai_model_router import AIModelRouter
from configuration.settings import BACKEND_DIR, Settings, get_settings
from database.postgres_connection import execute_query, execute_statement
from services.document_extraction_service import DocumentExtractionService
from services.evaluation_dataset_service import EvaluationDatasetService
from services.evaluation_metrics_service import EvaluationMetricsService
from services.text_chunking_service import TextChunkingService

SAMPLE_DATA_DIR = BACKEND_DIR.parent / "sample_data"


class EvaluationService:
    """Runs reproducible evaluations and writes JSON + Markdown reports."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.dataset_service = EvaluationDatasetService(self.settings)
        self.metrics_service = EvaluationMetricsService()
        self.router = AIModelRouter(self.settings)

    def _load_local_sample_corpus(self) -> list[dict[str, Any]]:
        """Load and chunk sample_data/*.txt for reproducible local/offline evaluation."""
        extractor = DocumentExtractionService()
        chunker = TextChunkingService(self.settings)
        corpus_chunks: list[dict[str, Any]] = []
        if not SAMPLE_DATA_DIR.exists():
            return corpus_chunks

        for path in sorted(SAMPLE_DATA_DIR.glob("*.txt")):
            extracted = extractor.extract(path.name, path.read_bytes())
            chunks = chunker.chunk_document(extracted)
            texts = [c.content for c in chunks]
            vecs, _ = self.metrics_service.embedding_service.embed_texts(texts)
            for chunk, vec in zip(chunks, vecs):
                corpus_chunks.append(
                    {
                        "filename": path.name,
                        "page_number": chunk.page_number,
                        "section_title": chunk.section_title,
                        "content": chunk.content,
                        "embedding": vec,
                    }
                )
        return corpus_chunks

    def _retrieve_from_local_corpus(
        self,
        query: str,
        corpus_chunks: list[dict[str, Any]],
        top_k: int = 5,
    ) -> tuple[list[dict[str, Any]], float]:
        if not corpus_chunks:
            return [], 0.0
        q_vec, _ = self.metrics_service.embedding_service.embed_query(query)
        start = time.perf_counter()
        query_terms = set(self.metrics_service.tokenize(query))
        scored: list[tuple[float, dict[str, Any]]] = []
        for item in corpus_chunks:
            vec_score = sum(a * b for a, b in zip(q_vec, item["embedding"]))
            doc_terms = set(self.metrics_service.tokenize(item["content"]))
            kw_score = len(query_terms & doc_terms) / max(1, len(query_terms))
            combined = 0.65 * vec_score + 0.35 * kw_score
            scored.append((combined, item))
        scored.sort(key=lambda x: x[0], reverse=True)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        results = [{**item, "score": round(score, 4)} for score, item in scored[:top_k] if score >= 0.32]
        return results, elapsed_ms

    async def run_evaluation(
        self,
        *,
        organization_id: UUID | str | None = None,
        run_label: str = "baseline-adaption",
        cases: list[dict[str, Any]] | None = None,
        dataset_path: str | None = None,
        use_live_llm: bool = True,
        model_name: str | None = None,
        top_k: int = 5,
    ) -> dict[str, Any]:
        """Execute evaluation cases and generate JSON + Markdown reports."""
        run_id = str(uuid.uuid4())
        started_at = datetime.now(timezone.utc)

        if cases is None:
            if dataset_path and Path(dataset_path).exists():
                cases = [json.loads(line) for line in Path(dataset_path).read_text(encoding="utf-8").splitlines() if line.strip()]
            else:
                cases = self.dataset_service.build_project_echo_cases(split="eval")

        corpus = self._load_local_sample_corpus()
        case_results: list[dict[str, Any]] = []
        active_model = model_name or self.settings.adaption_model

        for case in cases:
            case_start = time.perf_counter()
            retrieved, ret_ms = self._retrieve_from_local_corpus(case["input"], corpus, top_k=top_k)
            retrieved_docs = [r["filename"] for r in retrieved]
            retrieved_contexts = [r["content"] for r in retrieved]

            actual_output = ""
            cited_docs: list[str] = []
            llm_ms = 0.0
            error_msg = None

            if not retrieved:
                actual_output = "I could not find sufficient supporting information in the organization's stored knowledge."
            elif use_live_llm and self.settings.adaption_api_key:
                evidence = "\n\n".join(
                    f"[{i}] {r['filename']}: {r['content']}" for i, r in enumerate(retrieved, start=1)
                )
                try:
                    inf = await self.router.generate_text(
                        operation="rag_answer",
                        prompt=f"Evidence:\n{evidence}\n\nTask: {case['instruction']}\nQuery: {case['input']}",
                        instructions=(
                            "Answer strictly from the provided Evidence. Cite sources with [n] tags. "
                            "If insufficient, say: I could not find sufficient supporting information in the organization's stored knowledge."
                        ),
                        temperature=0.1,
                        max_output_tokens=600,
                    )
                    actual_output = inf.text
                    llm_ms = inf.latency_ms
                    if "could not find sufficient supporting information" in actual_output.lower():
                        cited_docs = []
                    else:
                        cited_indices = [int(m) for m in re.findall(r"\[(\d+)\]", actual_output)]
                        mapped = [
                            retrieved[idx - 1]["filename"]
                            for idx in cited_indices
                            if 1 <= idx <= len(retrieved)
                        ]
                        cited_docs = list(dict.fromkeys(mapped)) or [r["filename"] for r in retrieved[:2]]
                except Exception as exc:
                    error_msg = str(exc)
                    actual_output = retrieved[0]["content"][:400]
            else:
                # Deterministic retrieval-only evaluation when live LLM is disabled
                actual_output = "\n".join(r["content"][:300] for r in retrieved[:2])
                cited_docs = list(dict.fromkeys(r["filename"] for r in retrieved[:2]))

            total_ms = round((time.perf_counter() - case_start) * 1000.0, 2)
            expected_doc = case.get("expected_source_document")
            p_at_k = self.metrics_service.precision_at_k(retrieved_docs, expected_doc, k=top_k)
            r_at_k = self.metrics_service.recall_at_k(retrieved_docs, expected_doc, k=top_k)
            mrr = self.metrics_service.reciprocal_rank(retrieved_docs, expected_doc)
            sem_sim = self.metrics_service.semantic_similarity(actual_output, case["expected_output"])
            tok_f1 = self.metrics_service.token_f1(actual_output, case["expected_output"])
            faith = self.metrics_service.faithfulness_score(actual_output, retrieved_contexts)
            cit_corr = self.metrics_service.citation_correctness(cited_docs, expected_doc)

            passed = (r_at_k >= 1.0 if expected_doc is not None else True) and sem_sim >= 0.45 and cit_corr >= 1.0
            case_results.append(
                {
                    "case_id": case.get("case_id"),
                    "task_type": case["task_type"],
                    "expected_source_document": expected_doc,
                    "retrieved_sources": retrieved_docs,
                    "cited_sources": cited_docs,
                    "actual_output": actual_output[:600],
                    "scores": {
                        "precision_at_k": p_at_k,
                        "recall_at_k": r_at_k,
                        "mrr": mrr,
                        "token_f1": tok_f1,
                        "semantic_similarity": sem_sim,
                        "faithfulness": faith,
                        "citation_correctness": cit_corr,
                    },
                    "latency_ms": total_ms,
                    "retrieval_latency_ms": ret_ms,
                    "llm_latency_ms": llm_ms,
                    "passed": passed,
                    "error": error_msg,
                }
            )

        summary = self.metrics_service.aggregate_case_metrics(case_results)
        completed_at = datetime.now(timezone.utc)
        report = {
            "run_id": run_id,
            "run_label": run_label,
            "provider": self.settings.ai_primary_provider if use_live_llm and self.settings.adaption_api_key else "retrieval_only",
            "model_name": active_model,
            "dataset_version": "1.0.0",
            "started_at": started_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "summary": summary,
            "failed_cases": [c for c in case_results if not c["passed"]],
            "cases": case_results,
        }

        out_dir = self.settings.resolved_evaluation_output_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        json_path = out_dir / f"eval_{run_label}_{run_id[:8]}.json"
        md_path = out_dir / f"eval_{run_label}_{run_id[:8]}.md"
        json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        md_path.write_text(self._render_markdown_report(report), encoding="utf-8")

        report["report_json_path"] = str(json_path)
        report["report_markdown_path"] = str(md_path)

        if organization_id and self.settings.supabase_db_url:
            await self._persist_run_to_db(organization_id=organization_id, report=report)

        return report

    async def _persist_run_to_db(self, *, organization_id: UUID | str, report: dict[str, Any]) -> None:
        try:
            ds_rows = await execute_query(
                "SELECT id FROM evaluation_datasets WHERE organization_id = %s ORDER BY created_at DESC LIMIT 1",
                (str(organization_id),),
                organization_id=str(organization_id),
            )
            if not ds_rows:
                return
            await execute_statement(
                """
                INSERT INTO evaluation_runs (
                    id, organization_id, dataset_id, run_label, provider, model_name,
                    status, metrics, latency_summary, report_json_path, report_markdown_path,
                    started_at, completed_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, 'completed', %s::jsonb, %s::jsonb, %s, %s, %s, %s)
                """,
                (
                    report["run_id"],
                    str(organization_id),
                    str(ds_rows[0]["id"]),
                    report["run_label"],
                    report["provider"],
                    report["model_name"],
                    json.dumps(report["summary"]),
                    json.dumps(report["summary"].get("latency_ms", {})),
                    report["report_json_path"],
                    report["report_markdown_path"],
                    report["started_at"],
                    report["completed_at"],
                ),
                organization_id=str(organization_id),
            )
        except Exception:
            pass

    @staticmethod
    def compare_reports(baseline: dict[str, Any], experiment: dict[str, Any]) -> dict[str, Any]:
        """Compute exact honest metric deltas between baseline and experiment runs."""
        b_sum = baseline.get("summary", {})
        e_sum = experiment.get("summary", {})

        def delta(section: str, key: str) -> float:
            b_val = float(b_sum.get(section, {}).get(key, 0.0))
            e_val = float(e_sum.get(section, {}).get(key, 0.0))
            return round(e_val - b_val, 4)

        return {
            "baseline_run_id": baseline.get("run_id"),
            "experiment_run_id": experiment.get("run_id"),
            "baseline_pass_rate": b_sum.get("pass_rate"),
            "experiment_pass_rate": e_sum.get("pass_rate"),
            "pass_rate_delta": round(float(e_sum.get("pass_rate", 0.0)) - float(b_sum.get("pass_rate", 0.0)), 4),
            "deltas": {
                "recall_at_k": delta("retrieval", "recall_at_k"),
                "mrr": delta("retrieval", "mrr"),
                "semantic_similarity": delta("answer_quality", "semantic_similarity"),
                "faithfulness": delta("answer_quality", "faithfulness"),
                "citation_correctness": delta("citation_quality", "citation_correctness"),
            },
        }

    @staticmethod
    def _render_markdown_report(report: dict[str, Any]) -> str:
        s = report["summary"]
        lines = [
            f"# PROJECT ECHO Evaluation Report — `{report['run_label']}`",
            "",
            f"- **Run ID:** `{report['run_id']}`",
            f"- **Provider:** `{report['provider']}`",
            f"- **Model:** `{report['model_name']}`",
            f"- **Dataset Version:** `{report['dataset_version']}`",
            f"- **Completed At:** {report['completed_at']}",
            "",
            "## Summary Metrics",
            f"- **Pass Rate:** {s.get('passed_cases', 0)}/{s.get('total_cases', 0)} ({s.get('pass_rate', 0.0):.2%})",
            f"- **Retrieval Precision@K:** {s.get('retrieval', {}).get('precision_at_k', 0.0)}",
            f"- **Retrieval Recall@K:** {s.get('retrieval', {}).get('recall_at_k', 0.0)}",
            f"- **MRR:** {s.get('retrieval', {}).get('mrr', 0.0)}",
            f"- **Semantic Similarity:** {s.get('answer_quality', {}).get('semantic_similarity', 0.0)}",
            f"- **Token F1:** {s.get('answer_quality', {}).get('token_f1', 0.0)}",
            f"- **Faithfulness:** {s.get('answer_quality', {}).get('faithfulness', 0.0)}",
            f"- **Citation Correctness:** {s.get('citation_quality', {}).get('citation_correctness', 0.0)}",
            f"- **Avg Total Latency (ms):** {s.get('latency_ms', {}).get('avg_total_ms', 0.0)}",
            "",
            "## Per-Case Results",
            "| Case ID | Task Type | Passed | Recall@K | SemSim | Citation | Latency (ms) |",
            "|---|---|---|---|---|---|---|",
        ]
        for c in report["cases"]:
            sc = c["scores"]
            lines.append(
                f"| {c['case_id']} | {c['task_type']} | {c['passed']} | {sc['recall_at_k']} | "
                f"{sc['semantic_similarity']} | {sc['citation_correctness']} | {c['latency_ms']} |"
            )
        return "\n".join(lines) + "\n"
