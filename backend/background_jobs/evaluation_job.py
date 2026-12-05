"""Background evaluation runner job."""

from __future__ import annotations

from uuid import UUID

from configuration.settings import Settings, get_settings
from services.evaluation_service import EvaluationService


async def run_evaluation_job(
    *,
    organization_id: UUID | str | None = None,
    run_label: str = "background-eval",
    use_live_llm: bool = True,
    settings: Settings | None = None,
) -> dict[str, object]:
    service = EvaluationService(settings or get_settings())
    return await service.run_evaluation(
        organization_id=organization_id,
        run_label=run_label,
        use_live_llm=use_live_llm,
    )
