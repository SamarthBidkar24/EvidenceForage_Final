# EvidenceForge

EvidenceForge is a human-governed research workspace. It persists sessions in Neon PostgreSQL, generates plans and reports through the configured OpenAI-compatible LLM endpoint, retrieves from a local FAISS index of arXiv abstracts, and pauses for researcher decisions at plan, source, evidence, and report review.

## Start the backend (PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For a new environment only, install backend dependencies first with `python -m pip install -r requirements.txt`.

The arXiv corpus and FAISS index are prepared separately with `python -m app.prepare_corpus`. That is a one-time corpus setup step; it is not needed to start the existing application. The first setup downloads `sentence-transformers/all-MiniLM-L6-v2`; later starts reuse the saved index and model cache.

Open Swagger UI at <http://127.0.0.1:8000/docs>. Configuration is read from the root `.env`; never commit that file. Database tables initialize at application startup. Research retrieval makes no LLM calls.

## Run the React frontend (PowerShell)

In a second PowerShell window from the project root:

```powershell
Set-Location .\frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. Vite proxies API and health requests to FastAPI at `http://127.0.0.1:8000`. To check the frontend before starting it, run `npm run typecheck` and `npm run build` from `frontend`.

`npm install` is needed only for a new frontend environment. For an existing install, start it with `Set-Location .\frontend; npm run dev` in a second PowerShell window.

## Research and source review API

1. Create a session with `POST /api/research`.
2. Generate/edit the plan with `POST /api/research/{id}/plan` and `PUT /api/research/{id}/plan`; approve it with `POST /api/research/{id}/plan/approve`.
3. Start retrieval with `POST /api/research/{id}/retrieval`. Inspect the source metadata, original abstracts and chunks with `GET /api/research/{id}/sources`; optionally pass `?task_id=task-1`.
4. Record a source decision with `PUT /api/research/{id}/sources/{document_id}/decision`. Example bodies: `{"decision":"accepted"}`, `{"decision":"low_confidence"}`, or `{"decision":"rejected","reason":"Outside the stated scope"}`. Rejections require a reason.
5. Request more results for an approved task with `POST /api/research/{id}/sources/additional/{task_id}`. Previously retrieved chunks for that task are excluded and saved decisions remain intact.
6. Approve source review with `POST /api/research/{id}/sources/approve` after deciding every retrieved source and accepting at least one. The session moves to `ready_for_evidence`.

## Evidence review API

After source review is approved, run `POST /api/research/{id}/evidence/run`. This extracts claims only from accepted and low-confidence chunks, compares evidence by task, and validates claims. Successful batches are checkpointed so retrying after an error skips completed batches. Inspect results and original source text with `GET /api/research/{id}/evidence`.

Record an evidence decision with `PUT /api/research/{id}/evidence/{evidence_id}/decision`; send `{"decision":"accepted","confirm_low_confidence":true}` when accepting evidence backed by a low-confidence source. Rejections require `{"decision":"rejected","reason":"..."}`. Unsupported items cannot be accepted. Review every comparison with `PUT /api/research/{id}/evidence/comparisons/{comparison_id}/decision`, using `{"decision":"retained"}` to retain both sides of a contradiction or `{"decision":"not_relevant","reason":"..."}`. Then call `POST /api/research/{id}/evidence/approve`; all evidence and comparisons require decisions, and at least one eligible evidence item must be accepted.

Successful evidence approval moves the session to `ready_for_report_instructions` for final report setup.

## Final report API

At `ready_for_report_instructions`, save optional presentation preferences using `PUT /api/research/{id}/report-instructions`, for example:

```json
{"title":"RAG Evaluation Review","intended_audience":"AI research team","preferred_format":"Technical report","required_depth":"Standard","focus_areas":["retrieval quality","evaluation metrics"],"presentation_instructions":"Keep results scoped to each study."}
```

Generate the initial report with `POST /api/research/{id}/report/draft`; inspect it with `GET /api/research/{id}/report/draft`. Citation numbers and source references are resolved by the backend from approved evidence. Edit sections with `PUT /api/research/{id}/report/draft`; edited factual statements require explicit review via `PUT /api/research/{id}/report/draft/review`. Regeneration is only triggered explicitly with `POST /api/research/{id}/report/regenerate`.

Explicitly approve with `POST /api/research/{id}/report/approve`. The approved report is available at `GET /api/research/{id}/report/final` and as Markdown at `GET /api/research/{id}/report/download`. Research history endpoints include saved report instructions, drafts, approved report, workflow data and audit events.

## Known limitations

- The local collection contains 60 research abstracts, not full papers. Findings and quotations can therefore lack full methodology, tables, or detailed results.
- Retrieval is limited to that prepared local collection; it does not search the web or fetch papers on demand.
- Groq rate limits can interrupt a research stage. Successful batches are persisted so the researcher can retry the unfinished stage.
- Citation integrity verifies evidence IDs, eligible decisions, source metadata, and quotation presence. It does not establish semantic correctness; human review remains required.
- The workspace has no authentication or multi-user access controls and is intended for a local demonstration environment.
