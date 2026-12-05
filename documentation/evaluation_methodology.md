# PROJECT ECHO — Evaluation Methodology

## Leak-Free Dataset Design (`services/evaluation_dataset_service.py`)
- **Evaluation split (`eval`)**: Grounded in `sample_data/` (Project Phoenix & Project Orion), covering:
  - `organizational_qa`
  - `decision_extraction`
  - `forgotten_knowledge_discovery`
  - `historical_solution_identification`
  - `conflict_identification`
  - `document_retrieval`
  - `source_grounded_answering` (negative abstention check)
- **Training split (`train`)**: Strictly disjoint synthetic examples for Adaptive Data / AutoScientist experiments.

## Deterministic & Embedding Metrics (`services/evaluation_metrics_service.py`)
- **Retrieval:** `Precision@K`, `Recall@K`, `MRR`
- **Answer Quality:** `Token F1`, `Semantic Similarity` (BGE-small cosine), `Faithfulness` (token grounding against retrieved chunks), `Hallucination Rate`
- **Citation Quality:** `Citation Correctness`
- **Latency:** `Embedding Latency`, `Retrieval Latency`, `LLM Latency`, `Total Response Time`

## Output Reports
Every run (`POST /api/v1/evaluation/run` or `scripts/run_evaluation.py`) produces:
- Machine-readable JSON report in `evaluation_results/eval_<label>_<id>.json`
- Human-readable Markdown report in `evaluation_results/eval_<label>_<id>.md`
- Honest metric comparison via `GET /api/v1/evaluation/compare/{baseline_id}/{experiment_id}`.
