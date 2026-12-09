from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from app.database import audit, connection, initialize_database
from app.evidence import run_evidence_agent
from app.llm import LLMError
from app.planner import Plan, create_plan
from app.retriever import metadata_credibility, retrieve
from app.reporting import ReportValidationError, apply_edit, build_citable_draft, build_fallback_content, render_markdown, report_evidence, validate_persisted_report
from app.synthesis import generate_report, has_sufficient_report_content, ReportInstructions


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="EvidenceForge", version="0.1.0", lifespan=lifespan)


class ResearchCreate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    research_question: str = Field(min_length=10, max_length=5000)
    objective: str = Field(default="", max_length=5000)
    scope: str = Field(default="", max_length=5000)
    researcher_name: str = Field(default="", max_length=200)


class PlanEdit(BaseModel):
    tasks: list[dict] = Field(min_length=1, max_length=10)


class SourceDecision(BaseModel):
    decision: str = Field(pattern="^(accepted|rejected|low_confidence)$")
    reason: str | None = Field(default=None, max_length=2000)


class EvidenceDecision(BaseModel):
    decision: str = Field(pattern="^(accepted|rejected)$")
    reason: str | None = Field(default=None, max_length=2000)
    confirm_low_confidence: bool = False


class ComparisonDecision(BaseModel):
    decision: str = Field(pattern="^(retained|not_relevant)$")
    reason: str | None = Field(default=None, max_length=2000)


class EditableStatement(BaseModel):
    statement_id: str | None = None
    text: str = Field(min_length=5, max_length=3000)
    evidence_ids: list[str] = Field(min_length=1, max_length=12)
    statement_type: Literal["reported_finding", "evidence_synthesis"] = "reported_finding"


class EditableTaskFindings(BaseModel):
    research_task_id: str
    findings: list[EditableStatement] = Field(default_factory=list, max_length=10)


class EditableComparison(BaseModel):
    comparison_id: str
    text: str = Field(min_length=5, max_length=3000)


class ReportEdit(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    executive_summary: list[EditableStatement] = Field(default_factory=list, max_length=8)
    objective_scope: str | None = Field(default=None, max_length=5000)
    methodology: str | None = Field(default=None, max_length=5000)
    key_findings: list[EditableTaskFindings] = Field(default_factory=list, max_length=8)
    comparison_discussion: list[EditableComparison] = Field(default_factory=list, max_length=12)
    conclusions: list[EditableStatement] = Field(default_factory=list, max_length=8)
    limitations: list[EditableStatement] = Field(default_factory=list, max_length=8)


class DraftReviewDecision(BaseModel):
    decision: Literal["accepted", "rejected"]
    statement_ids: list[str] = Field(default_factory=list, max_length=80)
    section_names: list[str] = Field(default_factory=list, max_length=4)
    reason: str | None = Field(default=None, max_length=2000)


class ReportInstructionsInput(ReportInstructions):
    pass


def get_session(conn, research_id: UUID):
    row = conn.execute("SELECT * FROM research_sessions WHERE id = %s", (research_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Research session not found")
    return row


def json_safe(row: dict) -> dict:
    return {key: (value.isoformat() if isinstance(value, datetime) else value) for key, value in row.items()}


@app.get("/health")
def health():
    try:
        with connection() as conn:
            conn.execute("SELECT 1")
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        raise HTTPException(503, f"Database unavailable: {exc.__class__.__name__}") from exc


@app.post("/api/research", status_code=201)
def create_research(body: ResearchCreate):
    research_id = uuid4()
    title = body.title or body.research_question[:100]
    try:
        with connection() as conn:
            row = conn.execute("""
                INSERT INTO research_sessions (id, title, research_question, objective, scope, researcher_name, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'draft') RETURNING *
            """, (research_id, title, body.research_question, body.objective, body.scope, body.researcher_name)).fetchone()
            audit(conn, research_id, "research_created", {"title": title})
        return json_safe(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not create research session: {exc.__class__.__name__}") from exc


@app.get("/api/research")
def list_research():
    try:
        with connection() as conn:
            rows = conn.execute("SELECT * FROM research_sessions ORDER BY created_at DESC").fetchall()
        return [json_safe(row) for row in rows]
    except Exception as exc:
        raise HTTPException(500, f"Could not list research sessions: {exc.__class__.__name__}") from exc


@app.get("/api/research/{research_id}")
def read_research(research_id: UUID):
    try:
        with connection() as conn:
            row = json_safe(get_session(conn, research_id))
            row["audit_events"] = [json_safe(event) for event in conn.execute(
                "SELECT * FROM audit_events WHERE research_id = %s ORDER BY created_at", (research_id,)
            ).fetchall()]
        return row
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not read research session: {exc.__class__.__name__}") from exc


@app.post("/api/research/{research_id}/plan")
def generate_research_plan(research_id: UUID):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "draft":
                raise HTTPException(409, "A plan can only be generated for a draft research session")
        plan = create_plan(session["research_question"], session["objective"], session["scope"])
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "draft":
                raise HTTPException(409, "Research status changed while generating the plan")
            workflow_data = dict(session["workflow_data"] or {})
            workflow_data["plan_draft"] = plan
            row = conn.execute("""
                UPDATE research_sessions SET original_plan = %s, workflow_data = %s,
                    status = 'plan_review', updated_at = now() WHERE id = %s RETURNING *
            """, (Jsonb(plan), Jsonb(workflow_data), research_id)).fetchone()
            audit(conn, research_id, "plan_generated", {"task_count": len(plan["tasks"])})
        return json_safe(row)
    except HTTPException:
        raise
    except LLMError as exc:
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"Could not generate research plan: {exc.__class__.__name__}") from exc


@app.put("/api/research/{research_id}/plan")
def edit_research_plan(research_id: UUID, body: PlanEdit):
    try:
        validated = Plan.model_validate({"tasks": body.tasks}).model_dump()
    except Exception as exc:
        raise HTTPException(422, f"Plan tasks are invalid: {exc}") from exc
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "plan_review" or not session["original_plan"]:
                raise HTTPException(409, "Only a generated plan awaiting review can be edited")
            workflow_data = dict(session["workflow_data"] or {})
            workflow_data["plan_draft"] = validated
            row = conn.execute("""
                UPDATE research_sessions SET workflow_data = %s, updated_at = now()
                WHERE id = %s RETURNING *
            """, (Jsonb(workflow_data), research_id)).fetchone()
            audit(conn, research_id, "plan_edited", {"task_count": len(validated["tasks"])})
        return json_safe(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not edit research plan: {exc.__class__.__name__}") from exc


@app.post("/api/research/{research_id}/plan/approve")
def approve_research_plan(research_id: UUID):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "plan_review":
                raise HTTPException(409, "Only a plan awaiting review can be approved")
            candidate = (session["workflow_data"] or {}).get("plan_draft")
            try:
                validated = Plan.model_validate(candidate).model_dump()
            except Exception as exc:
                raise HTTPException(409, f"A valid plan is required for approval: {exc}") from exc
            row = conn.execute("""
                UPDATE research_sessions SET approved_plan = %s, status = 'approved', updated_at = now()
                WHERE id = %s RETURNING *
            """, (Jsonb(validated), research_id)).fetchone()
            audit(conn, research_id, "plan_approved", {"task_count": len(validated["tasks"])})
        return json_safe(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not approve research plan: {exc.__class__.__name__}") from exc


def get_sources_state(session: dict) -> dict:
    return dict((session["workflow_data"] or {}).get("source_review") or {"sources": [], "review_approved": False})


def add_retrieval_results(state: dict, result_by_task: dict[str, list[dict]]) -> int:
    sources = {source["document_id"]: source for source in state["sources"]}
    added = 0
    for task_id, results in result_by_task.items():
        for result in results:
            document = result["document"]
            source = sources.get(document["document_id"])
            if source is None:
                source = {
                    "document_id": document["document_id"],
                    "title": document["title"],
                    "authors": document["authors"],
                    "source_url": document["source_url"],
                    "publication_date": document["publication_date"],
                    "collection_date": document["collection_date"],
                    "publisher": document["publisher"],
                    "document_type": document["document_type"],
                    "original_content": document["content"],
                    "pdf_url": document.get("pdf_url"),
                    "content_availability": document.get("content_availability", "abstract"),
                    "credibility": metadata_credibility(document),
                    "decision": "pending",
                    "rejection_reason": None,
                    "task_associations": [],
                }
                sources[document["document_id"]] = source
            else:
                if document.get("pdf_url"):
                    source["pdf_url"] = document["pdf_url"]
                if document.get("content_availability") == "full_text":
                    source["content_availability"] = "full_text"
            association = next((a for a in source["task_associations"] if a["task_id"] == task_id), None)
            if association is None:
                association = {"task_id": task_id, "chunks": []}
                source["task_associations"].append(association)
            if not any(c["chunk_id"] == result["chunk_id"] for c in association["chunks"]):
                association["chunks"].append({
                    "chunk_id": result["chunk_id"],
                    "content": result["content"],
                    "section_name": result.get("section_name"),
                    "page_start": result.get("page_start"),
                    "page_end": result.get("page_end"),
                    "content_availability": result.get("content_availability", "abstract"),
                    "similarity_score": result["similarity_score"],
                    "bm25_score": result.get("bm25_score"),
                    "rrf_score": result.get("rrf_score"),
                    "semantic_rank": result.get("semantic_rank"),
                    "bm25_rank": result.get("bm25_rank"),
                    "search_query": next((t["search_query"] for t in state["approved_tasks"] if t["task_id"] == task_id), ""),
                })
                added += 1
    state["sources"] = list(sources.values())
    return added


def persist_workflow(conn, research_id: UUID, session: dict, state: dict, event_type: str, details: dict):
    workflow_data = dict(session["workflow_data"] or {})
    workflow_data["source_review"] = state
    row = conn.execute(
        "UPDATE research_sessions SET workflow_data = %s, updated_at = now() WHERE id = %s RETURNING *",
        (Jsonb(workflow_data), research_id),
    ).fetchone()
    audit(conn, research_id, event_type, details)
    return row


@app.post("/api/research/{research_id}/retrieval")
def start_retrieval(research_id: UUID):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "approved" or not session["approved_plan"]:
                raise HTTPException(409, "Plan approval is required before retrieval")
            workflow_data = dict(session["workflow_data"] or {})
            if workflow_data.get("source_review") is not None:
                raise HTTPException(409, "Retrieval already started; use the additional-sources endpoint")
            tasks = session["approved_plan"]["tasks"]
        results = retrieve(tasks)
        state = {"approved_tasks": tasks, "sources": [], "review_approved": False}
        count = add_retrieval_results(state, results)
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "approved" or (session["workflow_data"] or {}).get("source_review") is not None:
                raise HTTPException(409, "Research workflow changed while retrieval was running")
            row = persist_workflow(conn, research_id, session, state, "retrieval_completed", {"source_count": len(state["sources"]), "chunk_count": count})
            conn.execute("UPDATE research_sessions SET status = 'source_review', updated_at = now() WHERE id = %s", (research_id,))
        row["status"] = "source_review"
        return json_safe(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, f"Local retrieval failed: {exc}") from exc


@app.get("/api/research/{research_id}/sources")
def list_sources(research_id: UUID, task_id: str | None = None):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            sources = get_sources_state(session)["sources"]
        if task_id:
            sources = [s for s in sources if any(a["task_id"] == task_id for a in s["task_associations"])]
        return {"research_id": str(research_id), "status": session["status"], "sources": sources}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not read retrieved sources: {exc.__class__.__name__}") from exc


@app.put("/api/research/{research_id}/sources/{document_id}/decision")
def decide_source(research_id: UUID, document_id: str, body: SourceDecision):
    if body.decision == "rejected" and not (body.reason and body.reason.strip()):
        raise HTTPException(422, "A reason is required when rejecting a source")
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "source_review":
                raise HTTPException(409, "Source decisions are only allowed during source review")
            state = get_sources_state(session)
            source = next((s for s in state["sources"] if s["document_id"] == document_id), None)
            if source is None:
                raise HTTPException(404, "Retrieved source not found")
            source["decision"] = body.decision
            source["rejection_reason"] = body.reason.strip() if body.decision == "rejected" and body.reason else None
            row = persist_workflow(conn, research_id, session, state, "source_decision", {"document_id": document_id, "decision": body.decision, "reason": source["rejection_reason"]})
        return json_safe(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not save source decision: {exc.__class__.__name__}") from exc


@app.post("/api/research/{research_id}/sources/additional/{task_id}")
def retrieve_additional_sources(research_id: UUID, task_id: str):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "source_review":
                raise HTTPException(409, "Additional retrieval is only allowed during source review")
            state = get_sources_state(session)
            task = next((t for t in state["approved_tasks"] if t["task_id"] == task_id), None)
            if task is None:
                raise HTTPException(404, "Research task not found in the approved plan")
            previously = {task_id: [chunk["chunk_id"] for source in state["sources"] for assoc in source["task_associations"] if assoc["task_id"] == task_id for chunk in assoc["chunks"]]}
        results = retrieve([task], previously)
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "source_review":
                raise HTTPException(409, "Research status changed while retrieving additional sources")
            # Merge into the latest workflow so decisions made while retrieval was running survive.
            state = get_sources_state(session)
            added = add_retrieval_results(state, results)
            row = persist_workflow(conn, research_id, session, state, "additional_sources_retrieved", {"task_id": task_id, "new_chunks": added})
        row["status"] = "source_review"
        return json_safe(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, f"Additional local retrieval failed: {exc}") from exc


@app.post("/api/research/{research_id}/sources/approve")
def approve_source_review(research_id: UUID):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "source_review":
                raise HTTPException(409, "Source collection is not awaiting review")
            state = get_sources_state(session)
            pending = [s["document_id"] for s in state["sources"] if s["decision"] == "pending"]
            accepted = [s for s in state["sources"] if s["decision"] == "accepted"]
            if pending:
                raise HTTPException(409, f"Every retrieved source needs a decision; pending count: {len(pending)}")
            if not accepted:
                raise HTTPException(409, "At least one source must be accepted before approval")
            state["review_approved"] = True
            conn.execute("UPDATE research_sessions SET status = 'ready_for_evidence', updated_at = now() WHERE id = %s", (research_id,))
            row = persist_workflow(conn, research_id, session, state, "source_review_approved", {"accepted_count": len(accepted), "rejected_count": sum(s["decision"] == "rejected" for s in state["sources"]), "low_confidence_count": sum(s["decision"] == "low_confidence" for s in state["sources"])})
            row["status"] = "ready_for_evidence"
        return json_safe(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not approve source review: {exc.__class__.__name__}") from exc


def save_evidence_pipeline(conn, research_id: UUID, workflow_data: dict, pipeline: dict, event: str, details: dict):
    workflow_data["evidence_pipeline"] = pipeline
    conn.execute("UPDATE research_sessions SET workflow_data = %s, updated_at = now() WHERE id = %s", (Jsonb(workflow_data), research_id))
    audit(conn, research_id, event, details)
    conn.commit()


@app.post("/api/research/{research_id}/evidence/run")
def run_evidence_stages(research_id: UUID):
    try:
        with connection() as conn:
            locked = conn.execute("SELECT pg_try_advisory_lock(hashtext(%s)) AS locked", (f"evidence:{research_id}",)).fetchone()["locked"]
            if not locked:
                raise HTTPException(409, "Evidence workflow is already running for this session")
            conn.commit()
            try:
                session = get_session(conn, research_id)
                if session["status"] != "ready_for_evidence":
                    raise HTTPException(409, "Evidence processing requires an approved source collection in ready_for_evidence status")
                workflow_data = dict(session["workflow_data"] or {})
                source_review = workflow_data.get("source_review") or {}
                if not source_review.get("review_approved"):
                    raise HTTPException(409, "Human source review approval is required")
                sources = source_review.get("sources", [])
                if not any(source.get("decision") == "accepted" for source in sources):
                    raise HTTPException(409, "At least one source must be accepted before evidence processing")
                pipeline = dict(workflow_data.get("evidence_pipeline") or {})
                pipeline["current_stage"] = "evidence_extraction"
                pipeline.pop("last_error", None)

                def checkpoint(current, event, details):
                    current["current_stage"] = event
                    save_evidence_pipeline(conn, research_id, workflow_data, current, event, details)

                try:
                    pipeline = run_evidence_agent(sources, session["approved_plan"]["tasks"], pipeline, checkpoint)
                    pipeline["current_stage"] = "waiting_for_evidence_review"
                    pipeline.pop("last_error", None)
                    workflow_data["evidence_pipeline"] = pipeline
                    conn.execute("UPDATE research_sessions SET workflow_data = %s, status = 'waiting_for_evidence_review', updated_at = now() WHERE id = %s", (Jsonb(workflow_data), research_id))
                    audit(conn, research_id, "evidence_review_ready", {"evidence_count": len(pipeline.get("extraction", {}).get("items", [])), "llm_calls": pipeline.get("llm_calls", 0)})
                    conn.commit()
                except Exception as exc:
                    pipeline["last_error"] = {"stage": pipeline.get("current_stage", "unknown"), "error_type": exc.__class__.__name__, "message": str(exc)[:500]}
                    save_evidence_pipeline(conn, research_id, workflow_data, pipeline, "evidence_stage_failed", pipeline["last_error"])
                    if isinstance(exc, HTTPException):
                        raise
                    if isinstance(exc, LLMError):
                        raise HTTPException(502, f"{pipeline['last_error']['stage']}: {exc}") from exc
                    raise HTTPException(502, f"{pipeline['last_error']['stage']} failed ({exc.__class__.__name__}): {exc}") from exc
                return json_safe(get_session(conn, research_id))
            finally:
                conn.execute("SELECT pg_advisory_unlock(hashtext(%s))", (f"evidence:{research_id}",))
                conn.commit()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not run evidence workflow: {exc.__class__.__name__}") from exc


def evidence_review_state(session: dict) -> dict:
    return dict((session["workflow_data"] or {}).get("evidence_pipeline") or {})


@app.get("/api/research/{research_id}/evidence")
def get_evidence(research_id: UUID):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            pipeline = evidence_review_state(session)
            source_state = (session["workflow_data"] or {}).get("source_review", {})
        sources = {source["document_id"]: {k: source.get(k) for k in ("title", "authors", "source_url", "pdf_url", "content_availability", "publication_date", "publisher", "document_type", "original_content", "decision", "credibility")} for source in source_state.get("sources", [])}
        for item in pipeline.get("extraction", {}).get("items", []):
            item["source_details"] = [sources.get(ref["source_id"]) for ref in item.get("support_references", [])]
        return {
            "research_id": str(research_id),
            "status": session["status"],
            "current_stage": pipeline.get("current_stage"),
            "evidence": pipeline.get("extraction", {}).get("items", []),
            "comparisons": pipeline.get("comparison", {}).get("groups", []),
            "task_coverage": _approved_task_coverage(session.get("approved_plan") or {}, pipeline, source_state.get("sources", [])) if pipeline.get("review_approved") else pipeline.get("critic", {}).get("task_coverage", []),
            "coverage_basis": "human_approved_evidence" if pipeline.get("review_approved") else "pre_review_estimate",
            "llm_calls": pipeline.get("llm_calls", 0),
            "last_error": pipeline.get("last_error"),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not read evidence review: {exc.__class__.__name__}") from exc


@app.put("/api/research/{research_id}/evidence/{evidence_id}/decision")
def decide_evidence(research_id: UUID, evidence_id: str, body: EvidenceDecision):
    if body.decision == "rejected" and not (body.reason and body.reason.strip()):
        raise HTTPException(422, "A reason is required when rejecting evidence")
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "waiting_for_evidence_review":
                raise HTTPException(409, "Evidence decisions are only allowed while evidence review is pending")
            workflow_data = dict(session["workflow_data"] or {})
            pipeline = workflow_data.get("evidence_pipeline", {})
            items = pipeline.get("extraction", {}).get("items", [])
            item = next((candidate for candidate in items if candidate["evidence_id"] == evidence_id), None)
            if item is None:
                raise HTTPException(404, "Evidence item not found")
            if body.decision == "accepted":
                if item["validation_status"] == "unsupported":
                    raise HTTPException(409, "Unsupported evidence cannot be accepted")
                low_confidence = any(ref.get("source_decision") == "low_confidence" for ref in item.get("support_references", []))
                if low_confidence and not body.confirm_low_confidence:
                    raise HTTPException(409, "Explicit low-confidence confirmation is required before accepting this evidence")
            item["review"] = {"decision": body.decision, "reason": body.reason.strip() if body.decision == "rejected" and body.reason else None, "confirmed_low_confidence": bool(body.confirm_low_confidence)}
            save_evidence_pipeline(conn, research_id, workflow_data, pipeline, "evidence_decision", {"evidence_id": evidence_id, **item["review"]})
        return {"evidence_id": evidence_id, "review": item["review"]}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not save evidence decision: {exc.__class__.__name__}") from exc


@app.put("/api/research/{research_id}/evidence/comparisons/{comparison_id}/decision")
def decide_comparison(research_id: UUID, comparison_id: str, body: ComparisonDecision):
    if body.decision == "not_relevant" and not (body.reason and body.reason.strip()):
        raise HTTPException(422, "A reason is required when marking a comparison not relevant")
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "waiting_for_evidence_review":
                raise HTTPException(409, "Comparison decisions are only allowed while evidence review is pending")
            workflow_data = dict(session["workflow_data"] or {})
            groups = workflow_data.get("evidence_pipeline", {}).get("comparison", {}).get("groups", [])
            comparison = next((item for group in groups for item in group.get("comparisons", []) if item["comparison_id"] == comparison_id), None)
            if comparison is None:
                raise HTTPException(404, "Evidence comparison not found")
            comparison["review_decision"] = body.decision
            comparison["review_reason"] = body.reason.strip() if body.decision == "not_relevant" and body.reason else None
            save_evidence_pipeline(conn, research_id, workflow_data, workflow_data["evidence_pipeline"], "comparison_decision", {"comparison_id": comparison_id, "decision": body.decision, "reason": comparison["review_reason"]})
        return {"comparison_id": comparison_id, "decision": comparison["review_decision"]}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not save comparison decision: {exc.__class__.__name__}") from exc


@app.post("/api/research/{research_id}/evidence/approve")
def approve_evidence_review(research_id: UUID):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "waiting_for_evidence_review":
                raise HTTPException(409, "Evidence review is not awaiting approval")
            workflow_data = dict(session["workflow_data"] or {})
            pipeline = workflow_data.get("evidence_pipeline", {})
            items = pipeline.get("extraction", {}).get("items", [])
            pending = sum(item.get("review", {}).get("decision") == "pending" for item in items)
            if pending:
                raise HTTPException(409, f"Every evidence item needs an explicit decision; pending count: {pending}")
            comparisons = [comparison for group in pipeline.get("comparison", {}).get("groups", []) for comparison in group.get("comparisons", [])]
            pending_comparisons = sum(item.get("review_decision", "pending") == "pending" for item in comparisons)
            if pending_comparisons:
                raise HTTPException(409, f"Every evidence comparison needs a review decision; pending count: {pending_comparisons}")
            accepted = [item for item in items if item.get("review", {}).get("decision") == "accepted" and item.get("validation_status") in {"verified", "needs_human_review"}]
            if not accepted:
                raise HTTPException(409, "At least one verified or human-reviewed evidence item must be accepted")
            for item in accepted:
                if any(ref.get("source_decision") == "low_confidence" for ref in item.get("support_references", [])) and not item.get("review", {}).get("confirmed_low_confidence"):
                    raise HTTPException(409, f"Evidence {item['evidence_id']} requires low-confidence confirmation")
            pipeline["review_approved"] = True
            pipeline["accepted_evidence_ids"] = [item["evidence_id"] for item in accepted]
            source_state = workflow_data.get("source_review") or {}
            pipeline["approved_task_coverage"] = _approved_task_coverage(session["approved_plan"], pipeline, source_state.get("sources", []))
            pipeline["coverage_gaps"] = [coverage for coverage in pipeline["approved_task_coverage"] if not coverage["sufficient_evidence"]]
            workflow_data["evidence_pipeline"] = pipeline
            conn.execute("UPDATE research_sessions SET workflow_data = %s, status = 'ready_for_report_instructions', updated_at = now() WHERE id = %s", (Jsonb(workflow_data), research_id))
            audit(conn, research_id, "evidence_review_approved", {"accepted_count": len(accepted), "coverage_gaps": len(pipeline["coverage_gaps"])})
            row = get_session(conn, research_id)
        return json_safe(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not approve evidence review: {exc.__class__.__name__}") from exc


@app.post("/api/research/{research_id}/evidence/reopen")
def reopen_evidence_review(research_id: UUID):
    """Reopen human evidence review before final approval and invalidate any dependent draft."""
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] not in {"ready_for_report_instructions", "waiting_for_draft_review"}:
                raise HTTPException(409, "Evidence review can only be reopened before final report approval")
            workflow_data = dict(session["workflow_data"] or {})
            pipeline = dict(workflow_data.get("evidence_pipeline") or {})
            if not pipeline.get("review_approved"):
                raise HTTPException(409, "Evidence review is not currently approved")
            report_state = dict(workflow_data.get("reporting") or {})
            if report_state.get("final_report") or session["status"] == "report_approved":
                raise HTTPException(409, "Evidence review cannot be reopened after final report approval")
            current_draft = report_state.pop("latest_draft", None)
            if current_draft:
                report_state.setdefault("draft_history", []).append(deepcopy(current_draft))
            report_state.pop("original_draft", None)
            report_state.pop("latest_reviewed_draft", None)
            report_state.pop("final_report", None)
            pipeline["review_approved"] = False
            pipeline.pop("accepted_evidence_ids", None)
            pipeline.pop("approved_task_coverage", None)
            pipeline.pop("coverage_gaps", None)
            pipeline["current_stage"] = "waiting_for_evidence_review"
            workflow_data["evidence_pipeline"] = pipeline
            workflow_data["reporting"] = report_state
            conn.execute(
                "UPDATE research_sessions SET workflow_data=%s, status='waiting_for_evidence_review', updated_at=now() WHERE id=%s",
                (Jsonb(workflow_data), research_id),
            )
            audit(conn, research_id, "evidence_review_reopened", {"invalidated_draft": bool(current_draft)})
            row = get_session(conn, research_id)
        return json_safe(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not reopen evidence review: {exc.__class__.__name__}") from exc


def _reporting_state(session: dict) -> dict:
    return dict((session["workflow_data"] or {}).get("reporting") or {})


def _approved_task_coverage(plan: dict, pipeline: dict, sources_state: list[dict] | None = None) -> list[dict]:
    eligible = report_evidence(pipeline)
    source_records = sources_state or []
    coverage = []
    for task in plan.get("tasks", []):
        task_id = task["task_id"]
        eligible_links = {
            (source["document_id"], chunk["chunk_id"])
            for source in source_records
            if source.get("decision") in {"accepted", "low_confidence"}
            for association in source.get("task_associations", [])
            if association.get("task_id") == task_id
            for chunk in association.get("chunks", [])
        }
        items = [
            item for item in eligible.values()
            if item.get("research_task_id") == task_id
            and any((ref.get("source_id"), ref.get("chunk_id")) in eligible_links for ref in item.get("support_references", []))
        ]
        verified = [item for item in items if item.get("validation_status") == "verified"]
        distinct_sources = {
            ref.get("source_id")
            for item in verified
            for ref in item.get("support_references", [])
            if ref.get("source_id") and (ref.get("source_id"), ref.get("chunk_id")) in eligible_links
        }
        sufficient = len(distinct_sources) >= 2
        coverage.append({
            "research_task_id": task_id,
            "evidence_count": len(items),
            "verified_evidence_count": len(verified),
            "distinct_verified_sources": len(distinct_sources),
            "required_distinct_verified_sources": 2,
            "coverage_status": "sufficient" if sufficient else "partial" if items else "no_supporting_evidence",
            "sufficient_evidence": sufficient,
        })
    return coverage


def _report_inputs(session: dict, pipeline: dict, instructions: dict) -> dict:
    eligible = report_evidence(pipeline)
    source_map = {s["document_id"]: s for s in (session["workflow_data"].get("source_review") or {}).get("sources", [])}
    evidence = []
    for item in eligible.values():
        refs = []
        for ref in item.get("support_references", []):
            source = source_map.get(ref["source_id"], {})
            source_chunk = next((chunk for association in source.get("task_associations", []) if association.get("task_id") == item["research_task_id"] for chunk in association.get("chunks", []) if chunk.get("chunk_id") == ref.get("chunk_id")), {})
            refs.append({
                **ref,
                **{k: source_chunk.get(k) for k in ("section_name", "page_start", "page_end", "content_availability")},
                "source_metadata": {k: source.get(k) for k in ("title", "authors", "publication_date", "source_url", "pdf_url", "publisher", "document_type", "content_availability")},
            })
        evidence.append({k: item.get(k) for k in ("evidence_id", "research_task_id", "claim", "relevant_context", "confidence_level", "confidence_explanation", "validation_status", "validation_explanation", "source_confidence")} | {"support_references": refs})
    eligible_ids = set(eligible)
    source_modes = {}
    for item in evidence:
        for ref in item["support_references"]:
            source_id = ref["source_id"]
            if ref.get("content_availability") == "full_text":
                source_modes[source_id] = "full_text"
            else:
                source_modes.setdefault(source_id, "abstract")
    comparisons = [
        comparison
        for group in pipeline.get("comparison", {}).get("groups", [])
        for comparison in group.get("comparisons", [])
        if comparison.get("review_decision") == "retained" and set(comparison.get("evidence_ids", [])) <= eligible_ids
    ]
    return {
        "research_question": session["research_question"], "objective": session["objective"], "scope": session["scope"],
        "plan": session["approved_plan"], "evidence": evidence, "comparisons": comparisons,
        "coverage_gaps": [item for item in _approved_task_coverage(session["approved_plan"], pipeline, (session["workflow_data"].get("source_review") or {}).get("sources", [])) if not item["sufficient_evidence"]],
        "corpus_summary": {"evidence_source_count": len(source_modes), "full_text_pdf_sources": sum(value == "full_text" for value in source_modes.values()), "abstract_only_sources": sum(value == "abstract" for value in source_modes.values())},
        "instructions": instructions,
    }


@app.put("/api/research/{research_id}/report-instructions")
def save_report_instructions(research_id: UUID, body: ReportInstructionsInput):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] not in {"ready_for_report_instructions", "waiting_for_draft_review"}:
                raise HTTPException(409, "Report instructions can only be changed before final report approval")
            report_state = _reporting_state(session)
            instructions = body.model_dump()
            instructions["title"] = instructions["title"] or session["title"]
            workflow_data = dict(session["workflow_data"] or {})
            report_state["instructions"] = instructions
            workflow_data["reporting"] = report_state
            conn.execute("UPDATE research_sessions SET workflow_data = %s, updated_at = now() WHERE id = %s", (Jsonb(workflow_data), research_id))
            audit(conn, research_id, "report_instructions_saved", {"title": instructions["title"], "focus_area_count": len(instructions["focus_areas"])})
        return {"research_id": str(research_id), "instructions": instructions}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not save report instructions: {exc.__class__.__name__}") from exc


def _generate_report_draft(research_id: UUID, regenerate: bool):
    lock_key = f"report:{research_id}"
    try:
        with connection() as conn:
            locked = conn.execute("SELECT pg_try_advisory_lock(hashtext(%s)) AS locked", (lock_key,)).fetchone()["locked"]
            if not locked:
                raise HTTPException(409, "Report synthesis is already running for this session")
            conn.commit()
            try:
                session = get_session(conn, research_id)
                report_state = _reporting_state(session)
                current = report_state.get("latest_draft")
                if regenerate:
                    if session["status"] != "waiting_for_draft_review" or not current:
                        raise HTTPException(409, "Explicit regeneration requires an existing draft awaiting review")
                elif session["status"] != "ready_for_report_instructions" or current:
                    raise HTTPException(409, "Initial synthesis requires ready_for_report_instructions and no existing draft")
                pipeline = (session["workflow_data"] or {}).get("evidence_pipeline", {})
                source_state = (session["workflow_data"].get("source_review") or {}).get("sources", [])
                pipeline["approved_task_coverage"] = _approved_task_coverage(session["approved_plan"], pipeline, source_state)
                pipeline["coverage_gaps"] = [item for item in pipeline["approved_task_coverage"] if not item["sufficient_evidence"]]
                if not pipeline.get("review_approved"):
                    raise HTTPException(409, "Human evidence approval is required before synthesis")
                instructions = report_state.get("instructions") or ReportInstructions(title=session["title"]).model_dump()
                if not instructions.get("title"):
                    instructions["title"] = session["title"]
                report_state["instructions"] = instructions
                previous_synthesis_error = (report_state.get("last_error") or {}).get("stage") == "synthesis_or_citation_validation"
                try:
                    report_inputs = _report_inputs(session, pipeline, instructions)
                    if previous_synthesis_error:
                        content = build_fallback_content(session, pipeline)
                    else:
                        report_state["llm_calls"] = report_state.get("llm_calls", 0) + 1
                        try:
                            content = generate_report(report_inputs)
                            if has_sufficient_report_content(content, session["approved_plan"], report_inputs["evidence"]):
                                content["_generation_method"] = "ai_synthesis"
                            else:
                                content = build_fallback_content(session, pipeline)
                        except Exception:
                            content = build_fallback_content(session, pipeline)
                    try:
                        draft = build_citable_draft(content, session, instructions, pipeline)
                    except ReportValidationError:
                        if content.get("_generation_method") == "deterministic_fallback":
                            raise
                        content = build_fallback_content(session, pipeline)
                        draft = build_citable_draft(content, session, instructions, pipeline)
                except Exception as exc:
                    report_state["last_error"] = {"stage": "synthesis_or_citation_validation", "error_type": exc.__class__.__name__, "message": str(exc)[:800]}
                    workflow_data = dict(session["workflow_data"] or {})
                    workflow_data["reporting"] = report_state
                    workflow_data["evidence_pipeline"] = pipeline
                    conn.execute("UPDATE research_sessions SET workflow_data=%s, updated_at=now() WHERE id=%s", (Jsonb(workflow_data), research_id))
                    audit(conn, research_id, "report_synthesis_failed", report_state["last_error"])
                    conn.commit()
                    if isinstance(exc, LLMError):
                        raise HTTPException(502, str(exc)) from exc
                    raise HTTPException(422, f"Draft was not saved: {exc}") from exc
                if current:
                    report_state.setdefault("draft_history", []).append(deepcopy(current))
                else:
                    report_state["original_draft"] = deepcopy(draft)
                report_state["latest_draft"] = draft
                report_state.pop("last_error", None)
                workflow_data = dict(session["workflow_data"] or {})
                workflow_data["reporting"] = report_state
                workflow_data["evidence_pipeline"] = pipeline
                conn.execute("UPDATE research_sessions SET workflow_data=%s, status='waiting_for_draft_review', updated_at=now() WHERE id=%s", (Jsonb(workflow_data), research_id))
                audit(conn, research_id, "report_draft_generated" if not regenerate else "report_draft_regenerated", {"version": draft["version"], "citation_count": len(draft["references"]), "llm_calls": report_state["llm_calls"]})
                row = get_session(conn, research_id)
                return json_safe(row)
            finally:
                conn.execute("SELECT pg_advisory_unlock(hashtext(%s))", (lock_key,))
                conn.commit()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not generate report draft: {exc.__class__.__name__}") from exc


@app.post("/api/research/{research_id}/report/draft")
def generate_report_draft(research_id: UUID):
    return _generate_report_draft(research_id, regenerate=False)


@app.post("/api/research/{research_id}/report/regenerate")
def regenerate_report_draft(research_id: UUID):
    return _generate_report_draft(research_id, regenerate=True)


@app.get("/api/research/{research_id}/report/draft")
def get_report_draft(research_id: UUID):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            report_state = _reporting_state(session)
            draft = report_state.get("latest_draft")
            if not draft:
                raise HTTPException(404, "No report draft has been generated")
            return {"research_id": str(research_id), "status": session["status"], "instructions": report_state.get("instructions"), "draft": draft, "markdown_preview": render_markdown(draft), "llm_calls": report_state.get("llm_calls", 0)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not read report draft: {exc.__class__.__name__}") from exc


@app.put("/api/research/{research_id}/report/draft")
def edit_report_draft(research_id: UUID, body: ReportEdit):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "waiting_for_draft_review":
                raise HTTPException(409, "Only a draft awaiting review can be edited")
            report_state = _reporting_state(session)
            previous = report_state.get("latest_draft")
            if not previous:
                raise HTTPException(404, "No draft exists to edit")
            pipeline = session["workflow_data"]["evidence_pipeline"]
            instructions = report_state.get("instructions", {})
            edit = body.model_dump(exclude_none=True)
            try:
                draft = apply_edit({}, session, instructions, pipeline, previous, edit)
                errors = validate_persisted_report(draft, session, pipeline)
                if errors:
                    raise ReportValidationError("Citation validation failed: " + "; ".join(errors[:8]))
            except (ReportValidationError, ValueError) as exc:
                raise HTTPException(422, str(exc)) from exc
            report_state.setdefault("draft_history", []).append(deepcopy(previous))
            report_state["latest_draft"] = draft
            workflow_data = dict(session["workflow_data"] or {})
            workflow_data["reporting"] = report_state
            conn.execute("UPDATE research_sessions SET workflow_data=%s, updated_at=now() WHERE id=%s", (Jsonb(workflow_data), research_id))
            audit(conn, research_id, "report_draft_edited", {"version": draft["version"]})
        return {"research_id": str(research_id), "draft": draft, "markdown_preview": render_markdown(draft)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not edit report draft: {exc.__class__.__name__}") from exc


@app.put("/api/research/{research_id}/report/draft/review")
def review_report_draft(research_id: UUID, body: DraftReviewDecision):
    if body.decision == "rejected" and not (body.reason and body.reason.strip()):
        raise HTTPException(422, "A reason is required to reject a draft statement")
    if not body.statement_ids and not body.section_names:
        raise HTTPException(422, "Provide statement_ids or section_names to review")
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "waiting_for_draft_review":
                raise HTTPException(409, "Draft review is not pending")
            report_state = _reporting_state(session)
            draft = report_state.get("latest_draft")
            if not draft:
                raise HTTPException(404, "No report draft exists")
            statements = []
            for key in ("executive_summary", "conclusions", "limitations", "comparison_discussion"):
                statements.extend(draft.get(key, []))
            for task in draft.get("key_findings", []):
                statements.extend(task.get("findings", []))
            for statement_id in body.statement_ids:
                statement = next((x for x in statements if x.get("statement_id") == statement_id), None)
                if statement is None or not statement.get("human_review_required"):
                    raise HTTPException(404, f"Edited statement requiring review not found: {statement_id}")
                statement["human_review_decision"] = body.decision
                statement["human_review_reason"] = body.reason.strip() if body.reason else None
            for section_name in body.section_names:
                if section_name not in draft.get("review_required_sections", []):
                    raise HTTPException(404, f"Edited section requiring review not found: {section_name}")
                draft.setdefault("section_review_decisions", {})[section_name] = {"decision": body.decision, "reason": body.reason.strip() if body.reason else None}
            workflow_data = dict(session["workflow_data"] or {})
            workflow_data["reporting"] = report_state
            conn.execute("UPDATE research_sessions SET workflow_data=%s, updated_at=now() WHERE id=%s", (Jsonb(workflow_data), research_id))
            audit(conn, research_id, "report_draft_reviewed", {"decision": body.decision, "statement_count": len(body.statement_ids), "section_count": len(body.section_names)})
        return {"draft": draft, "reviewed_statements": len(body.statement_ids), "reviewed_sections": len(body.section_names)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not record draft review: {exc.__class__.__name__}") from exc


@app.post("/api/research/{research_id}/report/approve")
def approve_final_report(research_id: UUID):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            if session["status"] != "waiting_for_draft_review":
                raise HTTPException(409, "Only a report draft awaiting review can be approved")
            report_state = _reporting_state(session)
            draft = report_state.get("latest_draft")
            if not draft:
                raise HTTPException(409, "A report draft is required")
            pipeline = session["workflow_data"]["evidence_pipeline"]
            failures = validate_persisted_report(draft, session, pipeline)
            if failures or not draft.get("citation_integrity", {}).get("valid"):
                raise HTTPException(409, "Final approval blocked by citation integrity failures: " + "; ".join(failures[:6]))
            statements = []
            for key in ("executive_summary", "conclusions", "limitations", "comparison_discussion"):
                statements.extend(draft.get(key, []))
            for task in draft.get("key_findings", []):
                statements.extend(task.get("findings", []))
            if any(item.get("human_review_required") and item.get("human_review_decision") != "accepted" for item in statements):
                raise HTTPException(409, "Every edited factual statement requires explicit acceptance before final approval")
            section_decisions = draft.get("section_review_decisions", {})
            if any(section_decisions.get(key, {}).get("decision") != "accepted" for key in draft.get("review_required_sections", [])):
                raise HTTPException(409, "Every edited report section requires explicit acceptance before final approval")
            final_report = deepcopy(draft)
            final_report["approved_at"] = datetime.now(timezone.utc).isoformat()
            final_report["markdown"] = render_markdown(final_report)
            report_state["latest_reviewed_draft"] = deepcopy(draft)
            report_state["final_report"] = final_report
            workflow_data = dict(session["workflow_data"] or {})
            workflow_data["reporting"] = report_state
            conn.execute("UPDATE research_sessions SET workflow_data=%s, status='report_approved', updated_at=now() WHERE id=%s", (Jsonb(workflow_data), research_id))
            audit(conn, research_id, "final_report_approved", {"citation_count": len(final_report["references"]), "section_count": final_report["section_count"]})
            row = get_session(conn, research_id)
        return json_safe(row)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not approve final report: {exc.__class__.__name__}") from exc


@app.get("/api/research/{research_id}/report/final")
def get_final_report(research_id: UUID):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            final_report = _reporting_state(session).get("final_report")
            if session["status"] != "report_approved" or not final_report:
                raise HTTPException(404, "No approved final report exists")
            return {"research_id": str(research_id), "status": session["status"], "report": final_report}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not read final report: {exc.__class__.__name__}") from exc


@app.get("/api/research/{research_id}/report/download")
def download_markdown_report(research_id: UUID):
    try:
        with connection() as conn:
            session = get_session(conn, research_id)
            final_report = _reporting_state(session).get("final_report")
            if session["status"] != "report_approved" or not final_report:
                raise HTTPException(409, "Only an approved report can be downloaded")
            markdown = final_report.get("markdown") or render_markdown(final_report)
        filename = f"evidenceforge-{research_id}.md"
        return Response(markdown, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Could not download Markdown report: {exc.__class__.__name__}") from exc
