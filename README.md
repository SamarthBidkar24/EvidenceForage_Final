# EvidenceForge

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-TypeScript-3178C6?logo=react&logoColor=white)](https://react.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![FAISS](https://img.shields.io/badge/Retrieval-FAISS%20%2B%20BM25-6C4AB6)](https://github.com/facebookresearch/faiss)

**Human-Governed Research Analyst** — an academic project that turns a research question into a reviewable, source-linked report while keeping consequential decisions with the researcher.

## The problem

LLM research workflows can produce plausible-sounding claims without reliable source trails, blur differences between studies, and move from retrieval to conclusions without human oversight. EvidenceForge makes research tasks, source decisions, quotations, evidence validation, coverage gaps, and report citations visible and reviewable through a persisted workflow.

## What it does

- Generates a focused research plan and pauses for explicit plan approval.
- Retrieves from a local academic corpus with hybrid semantic and keyword search.
- Records source acceptance, rejection reasons, and low-confidence decisions.
- Extracts claims from approved chunks, checks exact quotation presence, compares findings, and runs Critic validation.
- Requires researcher decisions on evidence and comparisons before synthesis.
- Creates a cited report draft and requires explicit final approval before Markdown export.
- Persists sessions and meaningful decisions in Neon PostgreSQL with an audit timeline.

EvidenceForge is distinctive in its review gates and claim-to-quotation-to-source traceability. Citation validation checks references and quotation presence; it does **not** prove semantic correctness.

## Technology

| Area | Technologies |
|---|---|
| API and workflow | Python, FastAPI, LangGraph, Pydantic |
| Language model | Groq through the OpenAI-compatible API |
| Persistence | Neon PostgreSQL, psycopg, JSONB |
| Retrieval | Sentence Transformers `all-MiniLM-L6-v2` (384 dimensions), FAISS `IndexFlatIP`, BM25, Reciprocal Rank Fusion |
| Corpus preparation | arXiv public metadata/PDFs, PyMuPDF, JSONL |
| User interface | React, TypeScript, Vite, Tailwind CSS, React Router, Lucide |

## Architecture and workflow

```mermaid
flowchart TD
    R[Researcher] <--> UI[React research workspace]
    UI <--> API[FastAPI]
    API <--> DB[(Neon PostgreSQL<br/>sessions, workflow JSONB, audit)]
    API --> P[LangGraph Planner]
    P --> G1{Human approves plan}
    G1 --> H[Hybrid local retrieval<br/>FAISS + BM25 + RRF]
    H --> G2{Human reviews sources}
    G2 --> E[Evidence extraction]
    E --> C[Comparison and Critic]
    C --> G3{Human reviews evidence}
    G3 --> S[Synthesis Agent<br/>or deterministic fallback]
    S --> V[Citation and quotation validation]
    V --> G4{Human reviews and approves draft}
    G4 --> F[Approved report and Markdown export]
```

### Human approval gates

1. **Plan review:** edit, add, or remove tasks before approval.
2. **Source review:** accept, reject with a reason, or mark low confidence.
3. **Evidence review:** accept or reject claims, confirm low-confidence sources, and review comparisons.
4. **Draft review:** inspect citations and explicitly approve the final report.

Rejected sources are excluded from evidence processing. Unsupported evidence cannot be approved for synthesis. No report is automatically published or approved.

## Hybrid retrieval

For each approved task, EvidenceForge retrieves up to 20 dense candidates and 20 BM25 candidates, combines their ranks with Reciprocal Rank Fusion (`k=60`), deduplicates chunks, and selects up to six results while preferring source diversity. Similarity and rank scores are retrieval measures, not confidence probabilities. Additional retrieval excludes previously reviewed chunks and preserves source decisions.

## Research corpus

The prepared local collection contains **60 original abstracts and 25 selected full-text arXiv papers**, represented by **1,704 searchable chunks**. Full-text PDFs are lightly parsed with PyMuPDF and section/page metadata is kept where available. The embedding model is `sentence-transformers/all-MiniLM-L6-v2`; the persisted FAISS index uses 384-dimensional normalized vectors and inner-product search. BM25 is built from local chunk metadata at runtime.

This is a finite, curated collection, not an exhaustive literature search. It is not rebuilt during normal application startup. Corpus preparation is only needed when preparing or replacing local collection artifacts.

## Project layout

```text
app/                         FastAPI routes, workflow agents, retrieval and reporting
  main.py                    API and workflow transitions
  planner.py                 LangGraph research planner
  retriever.py               FAISS + BM25 retrieval and source ranking
  evidence.py                Extraction, comparison and Critic stages
  synthesis.py               Structured report synthesis and aliases
  reporting.py               Citation validation, fallback and Markdown rendering
  database.py, config.py     PostgreSQL and environment configuration
data/research_corpus/        Local documents, chunks, FAISS index, PDFs and backups
frontend/                    React + TypeScript + Vite application
reports/                     Exported approved Markdown reports
README.md                    Setup and project guide
EVALUATION.md                Practical research-quality evaluation
BUILD_PROGRESS.md            Current milestone status
```

## Prerequisites

- Windows 11 with PowerShell
- Python 3.12 and the project `.venv`
- Node.js and npm
- A PostgreSQL-compatible Neon database
- A Groq API key and configured OpenAI-compatible model endpoint
- Existing corpus files and embedding model cache for the prepared demo setup

## Installation and configuration

From the project root, create or activate the virtual environment and install backend requirements:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Install frontend dependencies once:

```powershell
Set-Location .\frontend
npm install
Set-Location ..
```

Create a root `.env` locally with your own values. Do not commit it or paste real secrets into documentation or issue trackers:

```dotenv
DATABASE_URL=postgresql://<user>:<password>@<host>/<database>?sslmode=require
LLM_API_KEY=<your-groq-api-key>
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=<your-supported-model-name>
```

Use the model configured for your Groq account; the application does not hard-code one. The application initializes its database tables at startup. It does not make LLM calls at startup.

## Run on Windows

Start FastAPI from the project root in one PowerShell window:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start Vite in a second PowerShell window:

```powershell
Set-Location .\frontend
npm run dev
```

Open the workspace at <http://127.0.0.1:5173> and the API documentation at <http://127.0.0.1:8000/docs>. Vite proxies API requests to FastAPI on port 8000.

For a new local corpus only, the preparation commands are `python -m app.prepare_corpus` and `python -m app.collect_fulltext`. They may download model or PDF data and are not part of routine startup; do not run them if using the prepared collection.

## Evaluation snapshot

The final practical session reused the question about adaptive or iterative RAG for multi-hop question answering. It retrieved 6 unique papers and 30 task/chunk associations. Four sources were accepted and two rejected. Eight claims were extracted; one table-attribution error was later rejected through human review, leaving seven approved evidence items.

| Result | Measured |
|---|---:|
| Tasks with sufficient coverage | 1 / 5 (20%) |
| Partially covered tasks | 2 / 5 |
| Tasks with no supporting evidence | 2 / 5 |
| Final report references | 7 |
| Citation integrity | Valid; 0 invalid references |

The sufficient-coverage rule remains two distinct verified source papers per task. Coverage gaps are disclosed and not filled with generated findings. The approved report used the **deterministic fallback** from human-approved claims after the one Groq synthesis response failed task/evidence validation. The fallback was explicitly reviewed and approved. The exported Markdown is in `reports/`. See [EVALUATION.md](EVALUATION.md) for the session record and [BUILD_PROGRESS.md](BUILD_PROGRESS.md) for the current build status.

## Known limitations

- Coverage remains incomplete: only one of five tasks met the two-source sufficiency criterion in the evaluated session.
- The final report for that session used the deterministic fallback; AI synthesis can return invalid evidence/task associations and is rejected by validation.
- PDF text extraction may lose table layout, equations, or section structure. Ambiguous table claims need careful human review.
- Citation integrity validates eligibility, IDs, source links, and quotation presence; it is not a semantic fact-check.
- Retrieval is limited to the prepared local corpus. There is no live web search, authentication, multi-user authorization, or production deployment hardening.

## Future scope

Possible next work includes improving table-aware PDF extraction, measuring task coverage on additional sessions, and improving the synthesis model's adherence to evidence/task aliases. Any expansion should preserve human review and the strict citation checks.
