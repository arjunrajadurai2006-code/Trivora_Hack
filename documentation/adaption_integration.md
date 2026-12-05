# PROJECT ECHO — Adaption Labs Integration Guide

## Verified SDK Version & Endpoints
- Official SDK: `adaption==0.20.0` (`from adaption import Adaption, AsyncAdaption`)
- Default Base URL: `https://api.prod.adaptionlabs.ai` (`ADAPTION_BASE_URL`)
- Authentication: `ADAPTION_API_KEY` environment variable

## Integrated Capabilities
1. **Hosted Model Inference (`ai_models/adaption_model.py`):**
   - `client.responses.create(...)` for RAG answers, conversational reasoning, and SSE streaming.
   - `client.chat.completions.create(..., response_format={"type": "json_object"})` for structured extraction (decisions, entities, conflicts, discovery explanations).
   - `client.models.list(type="hosted")` for live model availability checks.
2. **Adaptive Data (`services/adaption_service.py`):**
   - `client.datasets.upload_file(path, name=...)`
   - `client.datasets.adapt(..., estimate=True)` — mandatory credit estimation (`estimated_credits_consumed`, `estimated_minutes`) before launching credit-consuming runs.
   - `client.datasets.adapt(..., estimate=False)` — gated behind `credit_approved=True` when `ADAPTION_REQUIRE_CREDIT_APPROVAL=true`.
   - `client.datasets.get_status(dataset_id)` and `client.datasets.with_streaming_response.download(dataset_id, file_format=...)`.
3. **AutoScientist (`services/adaption_service.py`):**
   - `client.autoscientist.list_models()` and `client.autoscientist.recommend_hyperparams(dataset_id=...)`
   - `client.autoscientist.create(...)` — gated behind explicit authorization.
   - `client.autoscientist.get(run_id)` and streaming `.tgz` checkpoint download verified via `run.status == "succeeded"` and `run.download_available`.

## Unsupported / Guarded Items
- AutoScientist training and Adaptive Data runs are never launched automatically during `pytest` or without explicit credit approval.
- Experimental checkpoints are stored under `model_cache/checkpoints/` and tracked in `model_experiments`; they never overwrite production inference automatically.
