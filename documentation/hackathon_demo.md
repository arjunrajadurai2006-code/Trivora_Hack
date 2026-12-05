# PROJECT ECHO — TRIVORA 2026 Hackathon Demonstration Guide

## Demonstration Sequence

### Step 1: Health & Adaption Connectivity
```bash
curl http://localhost:8000/api/v1/health
curl http://localhost:8000/api/v1/health/adaption
```

### Step 2: Ingest Two Cross-Project Sample Scenarios
Run `python scripts/create_sample_data.py` or upload `sample_data/*.txt` via `POST /api/v1/documents/upload`:
- **Project Phoenix (`33333333-3333-3333-3333-333333333331`):** `meeting_notes.txt`, `project_report.txt`, `historical_database_issue.txt`, `historical_solution.txt`
- **Project Orion (`33333333-3333-3333-3333-333333333332`):** `current_database_issue.txt`

### Step 3: Cited Organizational Q&A (`POST /api/v1/chat`)
Ask: *"Why did Project Phoenix replace shared static API keys?"*
- Adaption `deepseek-v4-flash` answers strictly from `meeting_notes.txt` with verified chunk citations.

### Step 4: Forgotten Knowledge Discovery (`POST /api/v1/discoveries/analyze`)
Submit `current_database_issue.txt` for Project Orion:
- ECHO matches **SOL-412 (`historical_solution.txt`)** from **Project Phoenix** (`prepare_threshold=None`, `pool_size=5`, `statement_timeout=15000`) and explains why it resolves Project Orion's `DuplicatePreparedStatement` error on port `6543`.

### Step 5: Conflict Detection (`GET /api/v1/conflicts`)
Shows the detected contradiction between `meeting_notes.txt` (15s timeout, Redis disabled) and `project_report.txt` (120s timeout, 300s Redis TTL) with `resolution_status=unresolved`.

### Step 6: Evaluation & Adaption Adaptive Data / AutoScientist
1. Generate datasets: `python scripts/create_evaluation_dataset.py`
2. Run baseline evaluation: `python scripts/run_evaluation.py --label baseline`
3. Upload training dataset to Adaption: `POST /api/v1/adaption/datasets/upload`
4. Request credit estimate: `POST /api/v1/adaption/datasets/adapt/estimate`
5. After explicit approval (`credit_approved=true`), run Adaptive Data (`POST /api/v1/adaption/datasets/adapt`), download adapted output, and compare against baseline via `GET /api/v1/evaluation/compare/{baseline_id}/{experiment_id}`.
6. Optional AutoScientist training: `POST /api/v1/adaption/training/recommend` -> `POST /api/v1/adaption/training`.
