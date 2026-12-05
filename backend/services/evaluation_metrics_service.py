"""Deterministic evaluation metrics for retrieval, answer quality, citations, and latency."""

from __future__ import annotations

import re
from typing import Any

import numpy as np

from services.embedding_service import EmbeddingService


class EvaluationMetricsService:
    """Computes reproducible retrieval, generation, citation, discovery, and latency metrics."""

    def __init__(self, embedding_service: EmbeddingService | None = None) -> None:
        self.embedding_service = embedding_service or EmbeddingService()

    @staticmethod
    def tokenize(text: str) -> list[str]:
        return re.findall(r"[a-zA-Z0-9_.\-]+", (text or "").lower())

    def token_f1(self, prediction: str, reference: str) -> float:
        pred_tokens = self.tokenize(prediction)
        ref_tokens = self.tokenize(reference)
        if not pred_tokens or not ref_tokens:
            return 1.0 if not pred_tokens and not ref_tokens else 0.0
        pred_counts: dict[str, int] = {}
        for t in pred_tokens:
            pred_counts[t] = pred_counts.get(t, 0) + 1
        overlap = 0
        for t in ref_tokens:
            if pred_counts.get(t, 0) > 0:
                overlap += 1
                pred_counts[t] -= 1
        if overlap == 0:
            return 0.0
        prec = overlap / len(pred_tokens)
        rec = overlap / len(ref_tokens)
        return round((2 * prec * rec) / (prec + rec), 4)

    def semantic_similarity(self, text_a: str, text_b: str) -> float:
        """Compute normalized BGE-small cosine similarity between two texts."""
        if not text_a.strip() or not text_b.strip():
            return 0.0
        vecs, _ = self.embedding_service.embed_texts([text_a, text_b], batch_size=2)
        sim = float(np.dot(np.array(vecs[0]), np.array(vecs[1])))
        return round(max(0.0, min(1.0, sim)), 4)

    @staticmethod
    def precision_at_k(retrieved_docs: list[str], expected_doc: str | None, k: int = 5) -> float:
        if not expected_doc:
            return 1.0 if not retrieved_docs else 0.0
        top_k = retrieved_docs[:k]
        if not top_k:
            return 0.0
        hits = sum(1 for d in top_k if d == expected_doc)
        return round(hits / len(top_k), 4)

    @staticmethod
    def recall_at_k(retrieved_docs: list[str], expected_doc: str | None, k: int = 5) -> float:
        if not expected_doc:
            return 1.0 if not retrieved_docs else 0.0
        return 1.0 if expected_doc in retrieved_docs[:k] else 0.0

    @staticmethod
    def reciprocal_rank(retrieved_docs: list[str], expected_doc: str | None) -> float:
        if not expected_doc:
            return 1.0 if not retrieved_docs else 0.0
        for idx, doc in enumerate(retrieved_docs, start=1):
            if doc == expected_doc:
                return round(1.0 / idx, 4)
        return 0.0

    def citation_correctness(self, cited_docs: list[str], expected_doc: str | None) -> float:
        if expected_doc is None:
            return 1.0 if not cited_docs else 0.0
        return 1.0 if expected_doc in cited_docs else 0.0

    def faithfulness_score(self, answer: str, retrieved_contexts: list[str]) -> float:
        """Measure token grounding of answer statements against retrieved evidence."""
        ans_tokens = set(self.tokenize(answer))
        if not ans_tokens:
            return 0.0
        if not retrieved_contexts:
            return 1.0 if "could not find sufficient supporting information" in answer.lower() else 0.0
        ctx_tokens = set(self.tokenize(" ".join(retrieved_contexts)))
        return round(len(ans_tokens & ctx_tokens) / len(ans_tokens), 4)

    def aggregate_case_metrics(self, case_results: list[dict[str, Any]]) -> dict[str, Any]:
        """Aggregate per-case scores and latencies into an evaluation summary."""
        if not case_results:
            return {"total_cases": 0}

        def avg(key: str) -> float:
            vals = [float(r["scores"][key]) for r in case_results if key in r.get("scores", {})]
            return round(sum(vals) / len(vals), 4) if vals else 0.0

        latencies = [float(r.get("latency_ms") or 0.0) for r in case_results]
        passed_count = sum(1 for r in case_results if r.get("passed"))

        return {
            "total_cases": len(case_results),
            "passed_cases": passed_count,
            "pass_rate": round(passed_count / len(case_results), 4),
            "retrieval": {
                "precision_at_k": avg("precision_at_k"),
                "recall_at_k": avg("recall_at_k"),
                "mrr": avg("mrr"),
            },
            "answer_quality": {
                "token_f1": avg("token_f1"),
                "semantic_similarity": avg("semantic_similarity"),
                "faithfulness": avg("faithfulness"),
                "hallucination_rate": round(1.0 - avg("faithfulness"), 4),
            },
            "citation_quality": {
                "citation_correctness": avg("citation_correctness"),
            },
            "latency_ms": {
                "avg_total_ms": round(sum(latencies) / len(latencies), 2),
                "max_total_ms": round(max(latencies), 2),
            },
        }
