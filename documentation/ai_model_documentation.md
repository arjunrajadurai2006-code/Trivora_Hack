# PROJECT ECHO — AI Model Documentation (Adaption-First)

## Model Routing Matrix

| Operation | Provider | Model / Engine | Responsibility |
|---|---|---|---|
| Document & Query Embeddings | Local (`sentence-transformers`) | `BAAI/bge-small-en-v1.5` (384-dim) | Independent vector generation cached in `model_cache/` |
| Semantic & Hybrid Retrieval | Supabase PostgreSQL | `pgvector` HNSW + `tsvector` FTS | Tenant-isolated candidate retrieval |
| RAG Answer Generation | Adaption Labs (Primary) | `deepseek-v4-flash` (configurable via `ADAPTION_MODEL`) | Grounded answers with `[n]` citations |
| Organizational Conversations | Adaption Labs (Primary) | `ADAPTION_MODEL` via `responses.create` | Context-aware follow-up reasoning |
| Decision & Knowledge Extraction | Adaption Labs (Primary) | `ADAPTION_MODEL` via `chat.completions.create` (`json_object`) | Structured extraction of decisions, events, entities |
| Forgotten Knowledge Explanations | Adaption Labs (Primary) | `ADAPTION_MODEL` | Evidence-based cross-project relevance explanations |
| Conflict Analysis | Adaption Labs (Primary) | `ADAPTION_MODEL` | Contradiction detection without guessing winners |
| Dataset Optimization | Adaption Labs | Adaptive Data (`datasets.adapt`) | Deduplication, rephrasing, reasoning trace generation |
| Model Experiments | Adaption Labs | AutoScientist (`autoscientist.create`) | Controlled LoRA/SFT experiments isolated from production |
| Optional Fallback (Explicit Only) | Ollama / Gemini | `qwen2.5:7b` / optional `gemini` | Disabled by default (`AI_ALLOW_FALLBACK=false`) |

## Verified Adaption Hosted Models (from `docs.adaptionlabs.ai`)
- `deepseek-v4-flash` (Default — 1,048,576 context window; 0.045 input / 0.14 output credits per 1M tokens)
- `qwen3.8-27b` (262,144 context; 0.039 / 1.25 credits per 1M tokens)
- `qwen3.5-397b` (131,072 context; 0.55 / 3.50 credits per 1M tokens)
- `gemma-4-31b-it` / `gemma-4-26b-a4b-it` (256,000 context)
- `glm-5.3-flash` (1,048,576 context) / `glm-5.2` (786,432 context)
