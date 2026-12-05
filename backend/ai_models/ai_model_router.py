"""Configurable AI Model Router defaulting to Adaption Labs for all reasoning tasks."""

from __future__ import annotations

import logging
from typing import Any, Literal

from ai_models.adaption_model import AdaptionInferenceClient, AdaptionProviderError, InferenceResult
from ai_models.embedding_model import LocalEmbeddingModel
from ai_models.gemini_model import OptionalGeminiClient
from ai_models.ollama_model import OllamaClient
from configuration.settings import Settings, get_settings

logger = logging.getLogger(__name__)

OperationType = Literal[
    "rag_answer",
    "conversation",
    "decision_extraction",
    "knowledge_extraction",
    "discovery_explanation",
    "conflict_analysis",
    "summarization",
    "evaluation_judge",
]


class AIModelRouter:
    """Routes AI tasks to Adaption Labs (primary) with explicit-only fallback."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.adaption = AdaptionInferenceClient(self.settings)
        self.ollama = OllamaClient(self.settings)
        self.gemini = OptionalGeminiClient(self.settings)
        self.embeddings = LocalEmbeddingModel(self.settings)

    def get_routing_table(self) -> dict[str, str]:
        """Return active provider/model assignments per capability."""
        primary = f"{self.settings.ai_primary_provider}:{self.settings.adaption_model}"
        if self.settings.ai_primary_provider == "ollama":
            primary = f"ollama:{self.settings.ollama_model}"
        elif self.settings.ai_primary_provider == "gemini":
            primary = f"gemini:{self.settings.gemini_model}"

        return {
            "document_embeddings": f"local:{self.settings.embedding_model}",
            "semantic_retrieval": "supabase_pgvector",
            "rag_answer": primary,
            "conversation": primary,
            "decision_extraction": primary,
            "knowledge_extraction": primary,
            "discovery_explanation": primary,
            "conflict_analysis": primary,
            "summarization": primary,
            "dataset_optimization": "adaption:adaptive_data",
            "model_experiments": "adaption:autoscientist",
            "fallback_enabled": str(self.settings.ai_allow_fallback).lower(),
        }

    async def generate_text(
        self,
        *,
        operation: OperationType,
        prompt: str,
        instructions: str,
        temperature: float = 0.2,
        max_output_tokens: int = 1200,
        previous_response_id: str | None = None,
        organization_id: str | None = None,
    ) -> InferenceResult:
        """Execute text generation via primary Adaption provider (explicit fallback only if enabled)."""
        provider = self.settings.ai_primary_provider

        if provider == "adaption":
            try:
                return await self.adaption.generate_response(
                    prompt=prompt,
                    instructions=instructions,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                    previous_response_id=previous_response_id,
                    organization_id=organization_id,
                )
            except AdaptionProviderError as exc:
                if self.settings.ai_allow_fallback and self.settings.ollama_enabled:
                    logger.warning("Adaption failed for %s (%s); explicit Ollama fallback triggered.", operation, exc)
                    return await self.ollama.generate_response(
                        prompt=prompt,
                        instructions=instructions,
                        temperature=temperature,
                    )
                raise

        if provider == "ollama":
            return await self.ollama.generate_response(
                prompt=prompt,
                instructions=instructions,
                temperature=temperature,
            )

        return await self.gemini.generate_response(
            prompt=prompt,
            instructions=instructions,
            temperature=temperature,
        )

    async def generate_structured_json(
        self,
        *,
        operation: OperationType,
        prompt: str,
        instructions: str,
        temperature: float = 0.1,
        max_tokens: int = 1600,
    ) -> tuple[dict[str, Any], InferenceResult]:
        """Execute structured JSON extraction via primary Adaption provider."""
        provider = self.settings.ai_primary_provider

        if provider == "adaption":
            try:
                return await self.adaption.generate_json(
                    prompt=prompt,
                    instructions=instructions,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            except AdaptionProviderError as exc:
                if self.settings.ai_allow_fallback and self.settings.ollama_enabled:
                    logger.warning("Adaption JSON failed for %s (%s); explicit Ollama fallback triggered.", operation, exc)
                    return await self.ollama.generate_json(
                        prompt=prompt,
                        instructions=instructions,
                        temperature=temperature,
                    )
                raise

        if provider == "ollama":
            return await self.ollama.generate_json(
                prompt=prompt,
                instructions=instructions,
                temperature=temperature,
            )

        return await self.gemini.generate_json(
            prompt=prompt,
            instructions=instructions,
            temperature=temperature,
        )

    async def check_all_models_health(self) -> dict[str, Any]:
        """Return health summary across Adaption, local embeddings, and optional Ollama."""
        adaption_status = await self.adaption.check_health()
        embedding_status = self.embeddings.health_check()
        ollama_status = await self.ollama.check_health()
        return {
            "primary_provider": self.settings.ai_primary_provider,
            "routing": self.get_routing_table(),
            "adaption": adaption_status,
            "embeddings": embedding_status,
            "ollama": ollama_status,
        }
